# ESCAPE dataset nomenclature

!!! warning

    Community draft, pending verification by ESCAPE/VRE maintainers. ESCAPE is a
    multi-science data lake with no single strict naming scheme; this page only
    records what the public ESCAPE/VRE documentation states. Where the sources
    disagree or are silent, that is said explicitly.

## Data Identifiers (DIDs)

Rucio identifies data as `scope:name`, for example
`ATLAS_LAPP_SP:DM.LeptonResonance.Data20015_10TeV` (a dataset). A file in the
same scope is `ATLAS_LAPP_SP:DM.LeptonResonance.Data20015_10TeV.root`.

## Scopes

Scopes are created by administrators, not by users, and are named
`Experiment_Institute_Project`. Documented examples:

| Scope           | Notes                                          |
| --------------- | ---------------------------------------------- |
| `ATLAS_LAPP_SP` | EOSC-Future Science Project (ATLAS, LAPP)      |
| `ATLAS_OD_EDU`  | ATLAS open data education                      |
| `CMS_CERN_AGC`  | listed in the VRE docs                         |
| `ET_OSB_MDC1`   | listed in the VRE docs                         |
| `KM3NET_ECAP_SP`| listed in the VRE docs                         |
| `EGO_INFN_GW`   | listed in the VRE docs                         |
| `test`          | listed in the VRE docs                         |

The docs do not describe per-user scopes such as `user.<name>`. Do not assume
they exist; check with `rucio_list_scopes` and `rucio_list_scopes_for_account`.

## Dataset names

Documentation asks that dataset names follow `ProjectType.DataDescription.DataType`
(e.g. `DM.LeptonResonance.Data20015_10TeV`). For EOSC-Future the ProjectType is
`DM` or `EU`. This is a recommendation for that project; other communities on
the data lake may name data differently.

## RSEs

RSEs are named by site and storage technology, e.g. `CERN-EOSPILOT`,
`CNAF-STORM`, `DESY-DCACHE`, `PIC-DCACHE`, `IN2P3_LAPP-DCACHE`, `CESNET-S3`.
The docs recommend choosing an RSE named after your institution, and note that
an RSE may not support your authentication method. `CERN-EOSPILOT` corresponds
to `/eos/eulake`, which is mounted in the VRE JupyterHub. One page instead
uses `EULAKE-1` in upload examples; the docs do not reconcile the two names.
Use `rucio_list_rses` for the current list.

## Searching

- Start with `rucio_list_scopes` to see which scopes exist.
- Then `rucio_list_dids` with a scope-qualified pattern, e.g. `ATLAS_LAPP_SP:*`
  or `ATLAS_OD_EDU:data*`. Scope names are case-sensitive and uppercase.
- The Rucio account name is the same as the IAM account name.

## Sources

- <https://vre-hub.github.io/docs/rucio> (scope format, scope list, RSE list, dataset name format, account name)
- <https://vre-hub.github.io/docs/notebook> (scope request, `CERN-EOSPILOT` = `/eos/eulake`, search patterns, `ATLAS_OD_EDU`)
- <https://rucio-datalake.docs.cern.ch/rucio_cli> (scope format, `EULAKE-1` upload examples, `list-dids ATLAS_LAPP_SP:*`)
- <https://rucio-datalake.docs.cern.ch/dlaas> (scope format, RSE choice guidance, DID syntax)
