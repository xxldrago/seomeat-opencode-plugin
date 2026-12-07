# Workbook Control adapter

Workbook control is an optional explicit-command surface. It may import a
batch request or export a status view, but Project Pack and Run Packs remain
canonical. Merely receiving an XLSX does not authorize queue execution,
network calls, profile changes or publication.

SEOMeat XLSX files must go through `content-semantic-analysis`, not this
control adapter. Do not reintroduce SQLite or background workbook watchers.

