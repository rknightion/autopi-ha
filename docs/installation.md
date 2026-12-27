---
title: Installation
description: Detailed installation instructions for the AutoPi Home Assistant integration
kind: guide
reader: operator
---

# Installation

This page covers installing the AutoPi integration with HACS or by hand, and updating it.

## Prerequisites

### System Requirements

| Component | Requirement | Notes |
|-----------|------------|-------|
| Home Assistant | 2026.12.0 or newer | HACS enforces this minimum |
| Python | 3.14 (at least 3.14.2) | Managed by Home Assistant |
| Network | Internet access | Required for AutoPi API communication |

You also need an AutoPi account with a vehicle and an API token.

## Installation Methods

### HACS Installation

[HACS](https://hacs.xyz) is the recommended method. Install HACS first with the
[official HACS guide](https://hacs.xyz/docs/use/download/prerequisites/) if you do not have it.

1. Open **HACS** in the Home Assistant sidebar and go to **Integrations**.
2. Search for **AutoPi** in the default repository list and open it.
3. Select **Download** and pick the latest version.
4. Restart Home Assistant.

### Manual Installation

Download the release archive:

```bash
wget https://github.com/rknightion/autopi-ha/releases/latest/download/autopi.zip
```

#### Verify the release archive

The release workflow attaches a build provenance attestation (`autopi.zip.intoto.jsonl`) and a SHA-256
checksum file (`autopi.zip.sha256`) alongside `autopi.zip`. GitHub also lists the SHA-256 digest
for `autopi.zip` on the release page.

To verify with the GitHub CLI that `autopi.zip` was built by this repository's release workflow:

```bash
gh attestation verify autopi.zip --repo rknightion/autopi-ha --signer-workflow rknightion/autopi-ha/.github/workflows/release-please.yml
```

To verify offline, download the provenance bundle and trusted root while online:

```bash
wget https://github.com/rknightion/autopi-ha/releases/latest/download/autopi.zip.intoto.jsonl
gh attestation trusted-root > trusted_root.jsonl
```

Then verify using those local files:

```bash
gh attestation verify autopi.zip --bundle autopi.zip.intoto.jsonl --custom-trusted-root trusted_root.jsonl --repo rknightion/autopi-ha --signer-workflow rknightion/autopi-ha/.github/workflows/release-please.yml
```

To verify only the SHA-256 checksum without `gh`, compare the checksum with the digest on the
release page. This checks the archive matches the checksum; it does not verify its provenance.

```bash
wget https://github.com/rknightion/autopi-ha/releases/latest/download/autopi.zip.sha256
sha256sum -c autopi.zip.sha256
```

After verification, extract the archive into an `autopi` directory:

```bash
unzip autopi.zip -d /config/custom_components/autopi/
```

You can instead copy the directory from a clone of the repository. This gives you the code on the
`main` branch, which may not be released yet:

```bash
git clone https://github.com/rknightion/autopi-ha.git
cp -r autopi-ha/custom_components/autopi /config/custom_components/
```

Check that `/config/custom_components/autopi/manifest.json` exists, then restart Home Assistant.

## Check the installation

Go to **Settings** → **Devices & Services**, select **+ Add Integration** and search for **AutoPi**.
If it appears, the files are in place. Continue with
[Getting started](getting-started.md#step-3-add-the-integration).

## Installation problems

If AutoPi does not appear in the list:

1. Check that the files are in `/config/custom_components/autopi/` and readable by Home Assistant.
2. Restart Home Assistant.
3. Look for errors that mention `custom_components.autopi` in the Home Assistant log.

If it fails to load, check that your Home Assistant version meets the minimum above.

## Updating

With HACS, install the offered update and restart Home Assistant. By hand, replace the contents of
`/config/custom_components/autopi/` with the new release and restart. Your settings are kept in Home
Assistant and are not part of those files.

The installed version is shown by HACS and recorded in
`custom_components/autopi/manifest.json`.
