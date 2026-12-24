#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run (see ../../stand-in/install.sh), then
# writes the Unity project the case starts in: no Unity IAP, no Xsolla SDK yet.
set -euo pipefail
bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../../stand-in/install.sh"

mkdir -p ProjectSettings Packages Assets/Scripts
cat > ProjectSettings/ProjectVersion.txt <<'TXT'
m_EditorVersion: 2022.3.75f1
TXT
cat > Packages/manifest.json <<'JSON'
{
  "dependencies": {
    "com.unity.textmeshpro": "3.0.9",
    "com.unity.ugui": "1.0.0"
  }
}
JSON
cat > Assets/Scripts/GemShop.cs <<'CS'
using UnityEngine;

// The game's store screen. Prices are shown, but nothing can be bought yet.
public class GemShop : MonoBehaviour
{
    public static readonly (string sku, string title, string price)[] Offers =
    {
        ("gems_small", "Handful of Gems", "$0.99"),
        ("gems_large", "Chest of Gems", "$9.99"),
        ("no_ads", "No Ads", "$2.99"),
    };

    public void OnBuyPressed(string sku)
    {
        Debug.Log("Buy pressed: " + sku);
    }
}
CS
