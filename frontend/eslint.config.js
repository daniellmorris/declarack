import globals from 'globals';
import react from 'eslint-plugin-react';

export default [{
  files: ['src/**/*.{js,jsx,mjs}'],
  languageOptions: {ecmaVersion: 'latest', sourceType: 'module', parserOptions: {ecmaFeatures: {jsx: true}}, globals: {...globals.browser, ...globals.node}},
  plugins: {react},
  rules: {
    'no-undef': 'error',
    'no-restricted-globals': ['error','navigation','event','name','status','screen','history','frames','parent','top','open','close','stop','find','print'],
    'no-unused-vars': ['error', {argsIgnorePattern: '^_', varsIgnorePattern: '^_', ignoreRestSiblings: true}],
    'react/jsx-uses-react': 'error',
    'react/jsx-uses-vars': 'error',
    'react/jsx-key': 'error',
  },
}];
