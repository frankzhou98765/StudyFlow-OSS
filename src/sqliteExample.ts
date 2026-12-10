export type SqliteCell = string | number | null;
export interface SqliteExample {
  query_label?:string;teaching_explanation?:string;additional_examples?:SqliteExample[];
  version: 'sqlite-example-1'; receipt_id: string; operation_id: string;
  input_sha256: string; sqlite_version: string; synthetic_input: true;
  input: {dialect: 'sqlite'; sql: string; tables: {name: string; columns: {name: string; type: string}[]; rows: SqliteCell[][]}[]};
  status: 'completed' | 'limited' | 'error'; complete: boolean;
  columns: string[]; rows: SqliteCell[][]; row_count: number | null;
  expected_count: number | null; expectation_matches: boolean | null;
  presentation: {intro: string; status: string; detail?: string | null; practice: string[]; prediction: string | null; setup_sql: string; scope: string};
}
