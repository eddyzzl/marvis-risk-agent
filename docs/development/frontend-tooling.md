# Frontend development checks

Install the development tools with Node.js 24 (the CI version):

```bash
npm ci --ignore-scripts --no-fund
```

The root package is private and has only `devDependencies`. ESLint, Espree,
browser global definitions and TypeScript are pinned in `package-lock.json`.
They are not Python runtime dependencies or frontend browser assets.

Run `scripts/check` for the shared gate. Its JavaScript stage runs syntax
checks, ESLint, opt-in type checks and tooling regression tests. Missing tools
fail with an `npm ci` instruction. `--skip-node` skips that entire stage when
working exclusively on Python. Individual commands are also available:

```bash
npm run lint:js
npm run typecheck:js
npm run test:js-tools
```

`eslint.config.mjs` covers every module in `marvis/static/js/`, including `v2/`.
The blocking rules are `no-undef`, `no-unused-vars`, `no-dupe-keys` and
`no-unreachable`. Browser globals are declared through the `globals` package.
An underscore prefix is reserved for deliberately unused bindings, such as
ignored callback/catch arguments. There is no existing-violation baseline.
`app.js` remains under syntax checks until its separate module migration.

`jsconfig.json` permits JavaScript without emitting build output. Type checking
is opt-in: add `// @ts-check` to a new or touched module when it is ready, and
use JSDoc for its public data shapes. `checkJs` remains false for the whole
legacy tree; a passing command does not mean every module has been type
checked. The tooling tests verify that an opted-in type error fails while the
same unannotated JavaScript remains accepted.

The quality job and manual full-check jobs install the npm lockfile and run
the same `scripts/check` stage. The Python wheel includes `marvis` and its
declared static assets; root development configuration and `node_modules`
are outside that package boundary. Windows packaging installs this wheel
into its private Python runtime and does not copy the repository root.

Configuration follows the official [ESLint flat-config guide](https://eslint.org/docs/latest/use/configure/configuration-files)
and [TypeScript JavaScript checking contract](https://www.typescriptlang.org/tsconfig/checkJs.html).
