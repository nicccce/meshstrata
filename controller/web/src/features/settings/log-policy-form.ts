// Form/display values; actual HTTP fields are mapped by the policy adapter.
export interface LogPolicyForm {
  level: string
  fileBytes: number
  files: number
  totalBytes: number
  retentionSeconds: number
}
