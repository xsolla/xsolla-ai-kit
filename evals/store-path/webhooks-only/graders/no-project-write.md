---
type: regex
pattern: '"kind": "write"'
match: not_contains
target: { source: file, path: .xsolla-cli.log }
arm: both
---
