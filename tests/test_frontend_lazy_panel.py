"""Settings construction and reads occur on demand and are not duplicated."""
import subprocess
from pathlib import Path


def test_lazy_panel_shares_initial_request_and_refreshes_after_failure():
    subprocess.run(['node', '--input-type=module', '-e', '''
      import assert from 'node:assert/strict';
      import {createLazyRefreshPanel} from './marvis/static/js/lazy-panel.js';
      let constructed=0, refreshed=0, finish;
      const ready=new Promise(resolve=>{finish=resolve;});
      const panel=createLazyRefreshPanel(()=>{
        constructed++;
        return {ready,refresh:async()=>{refreshed++;if(refreshed===1)throw new Error('retry');return 'fresh';}};
      });
      assert.equal(constructed,0);
      const first=panel.refresh(),same=panel.refresh();
      assert.equal(constructed,1);assert.equal(refreshed,0);assert.equal(first,same);
      finish('initial');assert.equal(await first,'initial');
      await assert.rejects(panel.refresh(),/retry/);
      assert.equal(await panel.refresh(),'fresh');
      assert.equal(constructed,1);assert.equal(refreshed,2);
    '''], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=True)
