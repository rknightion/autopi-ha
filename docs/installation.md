---
title: Installation
description: Detailed installation instructions for the AutoPi Home Assistant integration
kind: guide
reader: operator
---

# Installation

Install AutoPi from the Home Assistant Marketplace or by hand. This guide also covers updates.

## Prerequisites

### System Requirements

| Component | Requirement | Notes |
|-----------|------------|-------|
| Home Assistant | 2026.12.0 or newer | Applies to both installation methods |
| Python | 3.14 (at least 3.14.2) | Managed by Home Assistant |
| Network | Internet access | Required for AutoPi API communication |

You also need an AutoPi account with a vehicle and an API token.

## Installation Methods

### Marketplace installation

AutoPi is in the built-in [Marketplace](https://www.home-assistant.io/integrations/marketplace/#installing-a-repository)
catalogue. You need Home Assistant administrator access to install it.
{ #hacs-installation }

1. Open **Settings > Marketplace**. On first use, read the community software warning
   and accept it if you want to proceed.
2. Search for **AutoPi** and open the `autopi-ha` repository.
3. Select **Install**, check the version and select **Install** again.
4. Restart Home Assistant if prompted, then [set up AutoPi](getting-started.md#step-3-add-the-integration).

### Manual Installation

Download the release archive:

```bash
wget https://github.com/rknightion/autopi-ha/releases/latest/download/autopi.zip
```

#### Verify the release archive

The release workflow attaches a build provenance attestation (`autopi.zip.intoto.jsonl`) and a SHA-256 <!-- codespell:ignore intoto -->
checksum file (`autopi.zip.sha256`) alongside `autopi.zip`. GitHub also lists the SHA-256 digest
for `autopi.zip` on the release page.

To verify with the GitHub CLI that `autopi.zip` was built by this repository's release workflow:

```bash
gh attestation verify autopi.zip --repo rknightion/autopi-ha --signer-workflow rknightion/autopi-ha/.github/workflows/release-please.yml
```

To verify offline, download the provenance bundle and trusted root while online:

```bash
wget https://github.com/rknightion/autopi-ha/releases/latest/download/autopi.zip.intoto.jsonl  # codespell:ignore intoto
gh attestation trusted-root > trusted_root.jsonl
```

Then verify using those local files:

```bash
gh attestation verify autopi.zip --bundle autopi.zip.intoto.jsonl --custom-trusted-root trusted_root.jsonl --repo rknightion/autopi-ha --signer-workflow rknightion/autopi-ha/.github/workflows/release-please.yml  # codespell:ignore intoto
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

If setup did not open, go to **Settings > Devices & services > Add integration** and
search for **AutoPi**. If it appears, the files are in place. Continue with
[Getting started](getting-started.md#step-3-add-the-integration).

## Installation problems

If AutoPi does not appear in the list:

1. Check that the files are in `/config/custom_components/autopi/` and readable by Home Assistant.
2. Restart Home Assistant.
3. Look for errors that mention `custom_components.autopi` in the Home Assistant log.

If it fails to load, check that your Home Assistant version meets the minimum above.

## Updating

For a Marketplace installation, go to **Settings > Updates**, select the AutoPi update and
install it. Restart Home Assistant if prompted.

For a manual installation, replace the contents of `/config/custom_components/autopi/` with
the new release and restart Home Assistant. Home Assistant stores your settings separately.
You can check the installed version in `custom_components/autopi/manifest.json`.
