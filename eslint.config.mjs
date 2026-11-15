import { defineConfig } from "eslint/config";
import globals from "globals";

export default defineConfig([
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
