# Production runtime assembly

The runtime template and Lua overlays reproduce the JavaScript module in combat build `ca02e6d97811b717`. The main Wasm builder prepares the base kernel. Assemble the runtime module with the matching external inputs before packaging that release.

```sh
python scripts/build_tome_production_runtime.py \
  --external-inputs local-runtime-inputs.json \
  --output /path/to/build/public/kernel_runtime.mjs
```

`local-runtime-inputs.json` contains four fields. Each field is a string containing the original JSON literal used by the release.

| Field | Input |
|---|---|
| `files` | Virtual path to Lua source map for locally installed DLC rules |
| `vaultFiles` | Virtual path to Lua source map for the vault rules |
| `vaultDirectories` | Lua source for the vault directory list |
| `bestiaryIndex` | Generated Lua index for the selected native encounters |

The deployment archive supplies these inputs, the native build outputs, and licensed artwork separately. With the release inputs, the output SHA-256 is `6e229547616d1b719a76ae6b152e4e411ff2d9fb84cca670d0f57e9e00e6fb8e`.
