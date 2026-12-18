import ts from "typescript-eslint";
export default ts.config(
  {
    ignores: [
      "dist/**",
      "src/schema.d.ts",
      "playwright-report/**",
      "test-results/**",
    ],
  },
  ...ts.configs.recommended,
);
