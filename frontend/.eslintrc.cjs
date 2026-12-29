module.exports = {
  root: true,
  env: { browser: true, es2022: true },
  extends: ['eslint:recommended', 'plugin:react/recommended', 'plugin:react/jsx-runtime', 'plugin:react-hooks/recommended'],
  ignorePatterns: ['dist', '.eslintrc.cjs'],
  parserOptions: { ecmaVersion: 'latest', sourceType: 'module' },
  settings: { react: { version: 'detect' } },
  plugins: ['react-refresh'],
  overrides: [{ files: ['*.config.js'], env: { node: true } }],
  // The project has no prop-types; that rule would only ask for a new dependency and boilerplate.
  rules: { 'react/prop-types': 'off', 'react-refresh/only-export-components': ['warn', { allowConstantExport: true }] },
};
