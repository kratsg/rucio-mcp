# CMS dataset nomenclature

!!! warning

    This is a **community draft pending verification by CMS experts**. It is
    compiled from public sources only (see [Sources](#sources)). Items marked
    _unverified_ were not confirmed by a primary CMS document.

## Data Identifiers (DIDs)

Rucio identifies all data objects as `scope:name`. All centrally produced CMS
data is in the `cms` scope [1]. CMS datasets are written in Rucio exactly as
they are written in DAS, after the `cms:` prefix [2]:

```
cms:/TTtoLNu2Q_TuneCP5_13p6TeV_powheg-pythia8/Run3Summer23DRPremix-130X_mcRun3_2023_realistic_v14-v2/AODSIM
```

**Mapping of CMS concepts onto Rucio** [1][3][4]:

| CMS concept | Rucio type | Example                                                    |
| ----------- | ---------- | ---------------------------------------------------------- |
| Dataset     | container  | `cms:/PrimaryDataset/ProcessedDataset/DataTier`            |
| Block       | dataset    | `cms:/PrimaryDataset/ProcessedDataset/DataTier#<block-id>` |
| File        | file       | `cms:/store/data/Run2018B/SingleMuon/MINIAOD/...`          |

!!! note

    The "dataset" physicists refer to in conversation is a **container** in
    Rucio. A block is a Rucio **dataset**, and its name is the container name
    plus `#<block-id>`. When searching with `rucio_list_dids`, use
    `did_type=container` to find CMS datasets, and `did_type=dataset` to find
    blocks.

File names are LFNs starting with `/store/` [4]. The full LFN grammar is not
documented in the sources used here (_unverified_), so use `rucio_list_files` or
`rucio_list_content` on a known dataset to see real file names rather than
constructing them.

## Dataset path convention

```
/PrimaryDataset/ProcessedDataset/DataTier
```

| Part               | Meaning                                                               |
| ------------------ | --------------------------------------------------------------------- |
| `PrimaryDataset`   | Physics content: trigger-based for data, simulated process for MC [5] |
| `ProcessedDataset` | Data-taking era / campaign plus processing details (see below)        |
| `DataTier`         | Data format of the files (see below)                                  |

**Real data** [6]: the processed dataset combines the data-taking era and the
reprocessing campaign.

```
/TauPlusX/Run2011A-12Oct2013-v1/AOD
```

Here `TauPlusX` is the primary dataset (a trigger-based stream, other examples:
`SingleMu`, `Jet`, `Tau`), `Run2011A` is the era, `12Oct2013` the reprocessing
campaign, and `AOD` the tier. The meaning of the `-v1` suffix is a processing
version in common usage but is not explained in the cited source (_unverified_).
Use DAS or `rucio_list_dids` to look up exact strings.

**Monte Carlo** [8]: the processed dataset starts with the campaign name
followed by a process/conditions string (the
`Run3Summer23DRPremix-130X_mcRun3_2023_realistic_v14-v2` below). Resubmission
and extension suffixes (`-vN`, `-extN`) are used in practice but are not
documented in the cited sources (_unverified_).

```
/TTtoLNu2Q_TuneCP5_13p6TeV_powheg-pythia8/Run3Summer23DRPremix-130X_mcRun3_2023_realistic_v14-v2/AODSIM
```

For Run 3 the primary dataset name follows
`PROCESS_BINNING_FILTER_TUNE_BEAME_ME-PS` (e.g.
`DYto2L-4Jets_TuneCP5_13p6TeV_madgraphMLM-pythia8`) [9]. Older campaigns used a
different template
(`PROCESS_RANGETYPE-RANGELOWToRANGEHIGH_FILTER_TUNE_COMMENT_COMENERGY-GENERATOR`)
[7], so primary dataset names are not uniform across eras.

No source found formally defines the acquisition-era or processing-string
grammar. Treat the fields above as readable labels, not a parseable format.

## Common data tiers

| Tier                                 | Description [10]                                                                                   |
| ------------------------------------ | -------------------------------------------------------------------------------------------------- |
| `RAW`                                | Packed detector readout; archived, not used for analysis                                           |
| `RECO`                               | Calibrated detector hits and low-level objects; very large                                         |
| `AOD`                                | Reduced RECO; main analysis format in Run 1                                                        |
| `MINIAOD`                            | Slimmer than AOD; introduced for Run 2                                                             |
| `NANOAOD`                            | Compact high-level objects only (~1-2 kB/event in Run 2)                                           |
| `GEN-SIM`                            | Generator particles plus simulated detector energy deposits                                        |
| `AODSIM`, `MINIAODSIM`, `NANOAODSIM` | Simulated counterparts of AOD, MINIAOD, NANOAOD (naming pattern; _unverified_ in a primary source) |

Multi-step simulation tiers such as `GEN-SIM-RAW`, `GEN-SIM-DIGI-RAW` and
`GEN-SIM-RECO` also exist [7][8], but their exact definitions were not confirmed
(_unverified_).

User-defined containers must end in `/USER`; other tiers (e.g. `/X/Y/MINIAOD`)
cannot be created by users [3]. Personal data uses the scope `user.<username>`,
e.g. `user.piperov:/Analyses/Hmumu2020/USER#block1` [3].

## Searching with `rucio_list_dids`

The `*` wildcard is standard Rucio name matching (CMS docs show `user.piperov:*`
[3]). The patterns below are illustrative and have not been validated against
the CMS Rucio server (_unverified_):

| Goal                                       | Pattern (with `did_type=container`)   |
| ------------------------------------------ | ------------------------------------- |
| All MINIAOD datasets of a stream           | `cms:/SingleMuon/*/MINIAOD`           |
| A given era                                | `cms:/SingleMuon/Run2018B-*/MINIAOD`  |
| A Run 3 MC campaign, one tier              | `cms:/*/Run3Summer23*/NANOAODSIM`     |
| Primary datasets of a process              | `cms:/TTto*/*/MINIAODSIM`             |
| Blocks of one dataset (`did_type=dataset`) | `cms:/<Primary>/<Processed>/<Tier>#*` |

Tips: always include the `cms:` scope; narrow by tier and campaign rather than
searching `cms:*`; to find a dataset's blocks, prefer `rucio_list_content` on
the container.

## Sources

1. CMS Rucio user docs, rules (scope `cms`; block = Rucio dataset, dataset =
   Rucio container; `cms:/CMS/DATA/SET/NAME#BLOCK-NAME`):
   <https://twiki.cern.ch/twiki/bin/view/CMSPublic/RucioUserDocsRules>
2. ServiceX issue "Understand how CMS uses rucio" (example container DID):
   <https://github.com/ssl-hep/ServiceX/issues/1152>
3. CMS Rucio user docs, containers (`#` blocks, `/USER` tier, `user.<name>:`
   scope, `cms:/store/data/...` file path, `list-dids` with `*`):
   <https://twiki.cern.ch/twiki/bin/view/CMSPublic/RucioUserDocsContainers>
4. Vaandering et al., "Transitioning CMS to Rucio Data Management" (CHEP 2020;
   blocks mapped to datasets, datasets to containers; LFN):
   <https://www.epj-conferences.org/articles/epjconf/pdf/2020/21/epjconf_chep2020_04033.pdf>
   (abstract as seen via search; the PDF itself returned 403)
5. CMSDAS 2019, "CMS Computing Offline and Data Access" (naming based on trigger
   for data, process for simulation):
   <https://indico.cern.ch/event/758324/contributions/3160265/attachments/1785675/2907700/CMS_Computing_Offline_and_Data_Access_-_CMSDAS_2019_4.pdf>
6. CMS Open Data guide, collision data (`/TauPlusX/Run2011A-12Oct2013-v1/AOD`):
   <https://cms-opendata-guide.web.cern.ch/analysis/datasim/collisiondata>
7. CMS PdmV, rules for dataset names (older template; example with
   `GEN-SIM-RAW`):
   <https://cms-pdmv.gitbook.io/project/mccontact/rules-for-dataset-names>
8. CERN Open Data, simulated dataset names (example
   `.../Summer11LegDR-PU_S13_START53_LV6-v1/AODSIM`):
   <https://opendata.web.cern.ch/docs/cms-simulated-dataset-names>
9. CMS PdmV, rules for Run 3 dataset names:
   <https://cms-pdmv.gitbook.io/project/mccontact/rules-for-run3-dataset-names>
10. CMS Open Data guide, data model (tier descriptions and event sizes):
    <https://cms-opendata-guide.web.cern.ch/cmssw/cmsswdatamodel>
