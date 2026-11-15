import { defineConfig } from "eslint/config";
import globals from "globals";

export default defineConfig([
  {
    name: "marvis/html-guard-tooling",
    files: ["scripts/check_html_interpolation.mjs", "scripts/html-interpolation/*.mjs"],
    languageOptions: { ecmaVersion: "latest", sourceType: "module", globals: globals.node },
    rules: {
      "no-undef": "error",
      "no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
      "no-dupe-keys": "error",
      "no-unreachable": "error",
    },
  },
  {
    name: "marvis/browser-modules",
    // app.js joins this gate after its M7 module migration.
    files: ["marvis/static/js/**/*.js"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: globals.browser,
    },
    linterOptions: {
      reportUnusedDisableDirectives: "error",
    },
    rules: {
      "no-undef": "error",
      // An underscore prefix declares an intentionally unused callback/catch
      // argument or destructured field; other unused bindings remain errors.
      "no-unused-vars": ["error", {
        argsIgnorePattern: "^_",
        caughtErrorsIgnorePattern: "^_",
        varsIgnorePattern: "^_",
      }],
      "no-dupe-keys": "error",
      "no-unreachable": "error",
    },
  },
]);
