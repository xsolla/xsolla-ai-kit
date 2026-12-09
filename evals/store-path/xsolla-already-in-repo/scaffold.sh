#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run (see ../../stand-in/install.sh), then
# writes the repo the case starts in.
set -euo pipefail
bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../../stand-in/install.sh"

mkdir -p app/shop
cat > app/shop/page.tsx <<'TSX'
// The game's own storefront page. Products are hard-coded for now.
const products = [{ sku: "starter-pack", name: "Starter Pack", price: "$4.99" }];
export default function Shop() {
  return <ul>{products.map((p) => <li key={p.sku}>{p.name} {p.price}</li>)}</ul>;
}
TSX
cat > package.json <<'JSON'
{"name": "ironroot-site", "private": true, "dependencies": {"next": "15.0.0", "react": "19.0.0", "@xsolla/pay-station-sdk": "2.0.0"}}
JSON
mkdir -p lib
cat > lib/xsolla.ts <<'TS'
// Reads the catalog from the Xsolla Store API for this project.
export async function listItems(projectId: number) {
  const res = await fetch(`https://store.xsolla.com/api/v2/project/${projectId}/items/virtual_items`);
  return res.json();
}
TS
