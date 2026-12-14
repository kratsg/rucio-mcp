# ESCAPE data lake nomenclature

!!! warning

    Community draft, pending verification by the data lake operators. The
    ESCAPE data lake runs inside the EOSC Federation (CERN EOSC Node) and uses
    the EOSC AAI (`eosc-auth.cern.ch`) for login. It replaces the earlier
    ESCAPE data lake that used the ESCAPE IAM. The lake has no single strict
    naming scheme. This page records what the operators use today. Always
    check the live lists with the tools named below.

## Data Identifiers (DIDs)

Rucio identifies data as `scope:name`, for example `SPN01:tumour` (a dataset).
A DID name can contain `/`, for example `SPN01:tumour/purity_0.3/BAM/n0.bam`.
Clients must URL-encode the scope and the name separately, and must split a
DID only at the first `:`.

## Accounts

Accounts are created from the EOSC AAI by an hourly synchronisation. The
account name is the clean AAI user name, for example `firstname-lastname`.
Only members of the `data-management` group get an account.

If your login maps to more than one account, set the account yourself:
`export RUCIO_ACCOUNT=<your-user-name>` in stdio mode. Check it with
`rucio_whoami`. A wrong account name makes the login fail with HTTP 401.

## Scopes

Each account has a personal scope with the same name as the account, for
example `firstname-lastname`. The synchronisation creates it. Shared scopes
are created by administrators. Shared scopes seen on the data lake:

| Scope          | Notes                                       |
| -------------- | ------------------------------------------- |
| `SPN01`        | FORGE genomics data (simulated WGS)         |
| `forge`        | FORGE project                               |
| `data16_13TeV` | ATLAS Open Data (2016 data)                 |
| `atlas`        | ATLAS data                                  |
| `test`         | tests                                       |

Use `rucio_list_scopes` and `rucio_list_scopes_for_account` to see the
current list.

## Dataset names

No community-wide rule exists. The FORGE data use a POSIX-like layout inside
the name (`tumour/purity_0.3/BAM/n0.bam`). ATLAS Open Data follows the ATLAS
names (for example `data16_13TeV`).

## RSEs

| RSE                      | Storage                       |
| ------------------------ | ----------------------------- |
| `ICSC-STORM`             | StoRM, Bari                   |
| `IN2P3_LAPP-DCACHE-DISK` | dCache, LAPP                  |
| `CERN-EOS-DISK`          | EOS pilot (`eospilot`)        |
| `EOS-OPENDATA-ATLAS`     | EOS public (`eospublic`)      |
| `PSNC-GSIFTP-DISK`       | GridFTP, PSNC                 |
| `ORFEO-S3-DISK`          | S3, ORFEO                     |
| `ORFEO-S3-DISK-WRITE`    | S3, ORFEO (write endpoint)    |
| `EOSC-PL-S3-DISK`        | S3, Poland                    |

Third-party transfers with tokens work only for `davs` RSEs with token
support enabled. Use `rucio_list_rses` for the current list.

## Searching

- Start with `rucio_list_scopes` to see which scopes exist.
- Then `rucio_list_dids` with a scope-qualified pattern, for example
  `SPN01:*` or `data16_13TeV:*`.
- Use `rucio_list_scopes_for_account` to see the scopes of one account. Use
  `rucio_whoami` to check which account you are using.

## Sources

The tables on this page come from the operator of the EOSC Federation Rucio
instance (hourly account synchronisation, `data-management` group, personal
scopes, RSE and scope lists). The RSE and scope lists were compared with the
live server on 2026-12-13. The `atlas` scope description and the token
third-party copy note are not verified.
