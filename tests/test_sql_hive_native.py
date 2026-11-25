"""Actual optional PyHive/Thrift over synthetic HTTP RPC; no business server."""

from decimal import Decimal

import httpx
import pyarrow.parquet as pq
import pytest

pytest.importorskip("pyhive.hive")
from TCLIService import TCLIService, ttypes as t  # noqa: E402
from thrift.protocol.TBinaryProtocol import TBinaryProtocol  # noqa: E402
from thrift.transport.TTransport import TMemoryBuffer  # noqa: E402

from marvis.data.sql_ingest import read_only_connect, SqlQueryTimeoutError  # noqa: E402
from marvis.data.sql_stream import stream_query_to_parquet  # noqa: E402
from tests.test_sql_warehouse import hive_spec  # noqa: E402


class Service:
    """Protocol fixture owns operations independently of the production client."""

    def __init__(self, *, stalled=False):
        self.operations = {}
        self.calls = []
        self.stalled = stalled
        self.ok = t.TStatus(statusCode=t.TStatusCode.SUCCESS_STATUS)

    def OpenSession(self, req):
        self.calls.append(("open", req.username))
        return t.TOpenSessionResp(status=self.ok, serverProtocolVersion=req.client_protocol,
                                 sessionHandle=t.TSessionHandle(t.THandleIdentifier(b"s" * 16, b"k" * 16)))

    def ExecuteStatement(self, req):
        key = len(self.operations).to_bytes(16, "big")
        schema = req.statement.startswith("DESCRIBE")
        rows = [("id", "bigint", ""), ("amount", "decimal(24,2)", "")] if schema else [
            (1, "100000000000000000000.12"), (2, None), (3, "0.01")]
        self.operations[key] = {"query": req.statement, "rows": rows, "schema": schema}
        self.calls.append(("execute", req.statement, req.runAsync))
        handle = t.TOperationHandle(t.THandleIdentifier(key, b"k" * 16),
                                    t.TOperationType.EXECUTE_STATEMENT,
                                    not req.statement.startswith("USE"))
        return t.TExecuteStatementResp(status=self.ok, operationHandle=handle)

    def GetOperationStatus(self, req):
        query = self.operations[req.operationHandle.operationId.guid]["query"]
        state = t.TOperationState.RUNNING_STATE if self.stalled and query.startswith("SELECT") else t.TOperationState.FINISHED_STATE
        return t.TGetOperationStatusResp(status=self.ok, operationState=state)

    def GetResultSetMetadata(self, req):
        op = self.operations[req.operationHandle.operationId.guid]
        definitions = [("col_name", t.TTypeId.STRING_TYPE), ("data_type", t.TTypeId.STRING_TYPE),
                       ("comment", t.TTypeId.STRING_TYPE)] if op["schema"] else [
                           ("id", t.TTypeId.BIGINT_TYPE), ("amount", t.TTypeId.DECIMAL_TYPE)]
        columns = [t.TColumnDesc(name, t.TTypeDesc([t.TTypeEntry(
            primitiveEntry=t.TPrimitiveTypeEntry(kind))]), index)
            for index, (name, kind) in enumerate(definitions)]
        return t.TGetResultSetMetadataResp(status=self.ok, schema=t.TTableSchema(columns))

    def FetchResults(self, req):
        op = self.operations[req.operationHandle.operationId.guid]
        rows, op["rows"] = op["rows"][:req.maxRows], op["rows"][req.maxRows:]
        self.calls.append(("fetch", op["query"], req.maxRows))
        width = 3 if op["schema"] else 2
        columns = []
        for index in range(width):
            values = [row[index] for row in rows]
            nulls = bytearray((len(values) + 7) // 8)
            integer = not op["schema"] and index == 0
            for pos, value in enumerate(values):
                if value is None:
                    nulls[pos // 8] |= 1 << (pos % 8)
                    values[pos] = 0 if integer else ""
            columns.append(t.TColumn(i64Val=t.TI64Column(values, bytes(nulls))) if integer
                           else t.TColumn(stringVal=t.TStringColumn(values, bytes(nulls))))
        return t.TFetchResultsResp(status=self.ok, hasMoreRows=bool(op["rows"]),
                                  results=t.TRowSet(startRowOffset=0, rows=[], columns=columns))

    def CancelOperation(self, req):
        self.calls.append(("cancel",))
        return t.TCancelOperationResp(status=self.ok)

    def CloseOperation(self, req):
        self.calls.append(("close_operation",))
        return t.TCloseOperationResp(status=self.ok)

    def CloseSession(self, req):
        self.calls.append(("close_session",))
        return t.TCloseSessionResp(status=self.ok)


@pytest.mark.parametrize("stalled", [False, True])
def test_native_driver_streams_decimal_nulls_and_cancels(tmp_path, monkeypatch, stalled):
    service = Service(stalled=stalled)
    processor = TCLIService.Processor(service)
    client = httpx.Client

    def rpc(request):
        assert request.url.scheme == "https"
        assert request.headers["content-type"] == "application/x-thrift"
        output = TMemoryBuffer()
        processor.process(TBinaryProtocol(TMemoryBuffer(request.content)), TBinaryProtocol(output))
        return httpx.Response(200, content=output.getvalue())

    monkeypatch.setattr("marvis.data.sql_hive_transport.httpx.Client",
                        lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(rpc)))
    connection = read_only_connect(hive_spec())
    path = tmp_path / "complete.parquet"
    try:
        if stalled:
            with pytest.raises(SqlQueryTimeoutError):
                stream_query_to_parquet(connection, "hive", "SELECT id, amount FROM risk.loans", path,
                                        batch_rows=2, timeout_seconds=.1)
            assert not path.exists()
            assert ("cancel",) in service.calls
        else:
            result = stream_query_to_parquet(connection, "hive", "SELECT id, amount FROM risk.loans", path, batch_rows=2)
            assert result.row_count == 3 and result.batches == 2
            assert pq.read_table(path).to_pydict() == {
                "id": [1, 2, 3], "amount": [Decimal("100000000000000000000.12"), None, Decimal("0.01")]}
            assert all(call[2] == 2 for call in service.calls if call[0] == "fetch" and call[1].startswith("SELECT"))
    finally:
        connection.close()
    assert service.calls[-1] == ("close_session",)
    assert len([call for call in service.calls if call[0] == "close_operation"]) == 3
    assert not list(tmp_path.glob(".sql-stream-*"))
