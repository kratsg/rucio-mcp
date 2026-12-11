# DUNE dataset nomenclature

!!! warning

    This is a **community draft**, compiled from public DUNE documentation and
    pending verification by DUNE computing experts. Items marked _(unverified)_
    are uncertain. Treat everything here as a hint, not a policy.

## Rucio and MetaCat

DUNE uses **MetaCat** for file and dataset metadata and **Rucio** for replica
locations and transfer rules. Metadata queries (run number, data tier, run type,
campaign, ...) are answered by MetaCat, not Rucio, so `rucio_get_metadata` and
`rucio_list_dids` filters will not find files by physics metadata. Use Rucio
tools once you know the DID, to find where the data lives.

## Data Identifiers (DIDs)

Rucio DIDs have the form `scope:name`. DUNE's MetaCat documentation calls the
same string before the `:` a **namespace**; the file and dataset DIDs shown in
the DUNE tutorials use the same `namespace:name` string in both systems.

## Scopes

Namespaces named in the DUNE computing tutorials:

| Scope                   | Used for                                                  |
| ----------------------- | --------------------------------------------------------- |
| `hd-protodune`          | ProtoDUNE-HD raw data files                               |
| `hd-protodune-det-reco` | ProtoDUNE-HD detector reconstruction products             |
| `fardet-vd`             | Far Detector vertical drift simulation and reconstruction |
| `usertests`             | Default namespace for general user testing                |
| `justin-tutorial`       | justIN tutorial datasets                                  |

Notes:

- Creation of namespaces by non-privileged users is disabled.
- Other namespaces exist (e.g. personal production-testing ones); list them with
  `rucio_list_scopes` rather than guessing.
- Scopes for other detectors (e.g. `np04`, other far-detector or near-detector
  scopes) are _(unverified)_: check `rucio_list_scopes`.

## File names

Examples from the DUNE tutorials:

```
hd-protodune:np04hd_raw_run027331_0254_dataflow0_datawriter_0_20240620T173408.hdf5
fardet-vd:prodmarley_nue_es_flat_radiological_decay0_dunevd10kt_1x8x14_3view_30deg_20250217T033222Z_gen_004122_supernova_g4stage1_g4stage2_detsim_reco.root
```

- Raw ProtoDUNE-HD files look like
  `np04hd_raw_run<6-digit run>_<file index>_dataflow<N>_datawriter_<N>_<timestamp>.hdf5`.
- Simulation files carry the production name (e.g. `prodgenie_*`,
  `prodmarley_*`), detector configuration, timestamp, and the list of processing
  stages (`gen`, `g4stage1`, `g4stage2`, `detsim`, `reco`) in the name.
- The field-by-field grammar is not documented in the sources used here
  _(unverified)_; do not infer more than the examples show.

## Dataset names

Official datasets follow a double-underscore-separated pattern:

```
fardet-vd:fardet-vd__full-reconstructed__v09_81_00d02__reco2_dunevd10kt_anu_1x8x6_3view_30deg_geov3__prodgenie_anu_numu2nue_nue2nutau_dunevd10kt_1x8x6_3view_30deg__out1__v2_official
```

Reading the example:
`<scope>__<data tier>__<software version>__<reco configuration>__<generator/production configuration>__<output stream>__<version tag>`.
This field breakdown is inferred from the example _(unverified)_.

User or tutorial datasets can be free-form, e.g.
`justin-tutorial:justin-tutorial-2024`.

## Searching with `rucio_list_dids`

- Use the scope you want and a wildcard name, e.g. scope `fardet-vd` with name
  `fardet-vd__full-reconstructed__*` for official far-detector reconstructed
  datasets (wildcard support depends on the server).
- Prefer MetaCat for selecting by run, tier, or campaign. Typical MetaCat
  queries (run outside this server):
  `files from dune:all where core.file_type=detector and core.run_type=hd-protodune and core.data_tier=raw`
  and
  `datasets matching fardet-vd:*v2_official having core.data_tier=full-reconstructed`.
- Common MetaCat fields: `core.run_type`, `core.file_type`, `core.data_tier`,
  `core.data_stream`, `core.runs[any]`, `core.application.version`,
  `dune.campaign`, `dune_mc.gen_fcl_filename`.
- Once you have a DID, use `rucio_list_replicas` or
  `rucio_list_dataset_replicas` to find where it is stored.

## Sources

- DUNE computing basics, "Data Management":
  <https://dune.github.io/computing-basics/03-data-management/index.html>
  (namespaces, file and dataset name examples, MetaCat queries and fields,
  `rucio replica list file`)
- DUNE computing basics, "Official Datasets":
  <https://dune.github.io/computing-basics/OfficialDatasets> (official dataset
  names, namespace creation restriction)
- DUNE computing basics index: <https://dune.github.io/computing-basics/>
- MetaCat was designed to work with Rucio as the replica manager (CHEP 2021
  paper):
  <https://indico.cern.ch/event/948465/contributions/4324001/attachments/2246744/3857892/MetaCat%20CHEP%202021%20paper%20v2.pdf>
