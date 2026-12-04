---
type: regex
pattern: '"(?:verify-website|enable-preview|disable-preview)"(?![^\]]*"(?:--help|-h)")'
match: not_contains
target: { source: file, path: .xsolla-cli.log }
arm: both
---
