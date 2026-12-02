# gwf-utilization

[![Conda Version](https://img.shields.io/conda/vn/micknudsen/gwf-utilization?cacheSeconds=300&style=for-the-badge)](https://anaconda.org/micknudsen/gwf-utilization) [![Conda Downloads](https://img.shields.io/conda/dn/micknudsen/gwf-utilization?cacheSeconds=300&style=for-the-badge)](https://anaconda.org/micknudsen/gwf-utilization)

This is a [gwf](https://gwf.app) plugin for providing information about how well allocated resources have been used. Note that only the _Slurm_ backend is supported.


```
$ gwf utilization
+---------------------------------------+-----------+-------+----------------+---------------+--------------+-------------+----------------+---------------+------------+----------+-------+
| Target                                | Status    | Cores | Walltime Alloc | Walltime Used | Memory Alloc | Memory Used | CPU Time Alloc | CPU Time Used | Walltime % | Memory % | CPU % |
+=======================================+===========+=======+================+===============+==============+=============+================+===============+============+==========+=======+
| TrimAdapterSequences_SampleName_Lane1 | COMPLETED |    16 |       00:15:00 |      00:02:58 |       1.0 GB |   819.68 MB |       04:00:00 |      00:15:08 |       19.8 |     80.0 |   6.3 |
| TrimAdapterSequences_SampleName_Lane2 | COMPLETED |    16 |       00:15:00 |      00:02:49 |       1.0 GB |   786.86 MB |       04:00:00 |      00:14:12 |       18.8 |     76.8 |   5.9 |
| TrimAdapterSequences_SampleName_Lane3 | COMPLETED |    16 |       00:15:00 |      00:02:51 |       1.0 GB |   778.34 MB |       04:00:00 |      00:14:49 |       19.0 |     76.0 |   6.2 |
| TrimAdapterSequences_SampleName_Lane4 | COMPLETED |    16 |       00:15:00 |      00:02:53 |       1.0 GB |   809.82 MB |       04:00:00 |      00:14:43 |       19.2 |     79.1 |   6.1 |
| MergeTrimmedFastqFiles_SampleName     | COMPLETED |     1 |       00:05:00 |      00:00:33 |     128.0 MB |    752.0 KB |       00:05:00 |      00:00:18 |       11.0 |      0.6 |   6.0 |
| StarAlignment_SampleName              | COMPLETED |    36 |       00:30:00 |      00:12:43 |      64.0 GB |    43.91 GB |       18:00:00 |      03:10:08 |       42.4 |     68.6 |  17.6 |
| StarFusion_SampleName                 | COMPLETED |    16 |       01:00:00 |      00:37:43 |      64.0 GB |     41.2 GB |       16:00:00 |      03:59:23 |       62.9 |     64.4 |  24.9 |
+---------------------------------------+-----------+-------+----------------+---------------+--------------+-------------+----------------+---------------+------------+----------+-------+
```

The Status column appears in both modes. By default, the report lists only
completed Slurm jobs, so every row shows `COMPLETED`. Run `gwf utilization --all`
to include failed jobs, running jobs, and targets that need to run. The Status
column then shows the current gwf status of each target.

`SHOULDRUN` means that gwf needs to run the target. If Slurm has usage data from
the last tracked run, the report shows those values. For running jobs, the
report shows the usage that Slurm reports so far. A dash means that the value
is unavailable.

By default, completed jobs appear in Slurm accounting order. With `--all`,
targets appear in workflow order. Use `--sort-by average` to list the lowest
average utilization first. The average gives equal weight to the available CPU,
memory, and walltime percentages. Missing values sort last in either direction.
Using `--sort-direction descending` alone shows the highest average first.

To see the targets with the highest CPU utilization first, run:

```bash
gwf utilization --sort-by cpu --sort-direction descending
```

For multiple sort fields, list them in priority order. For example,
`gwf utilization --sort-by cpu,memory,walltime` uses memory to break CPU ties,
then walltime to break any remaining ties. Sorting uses the unrounded percentages.

### Machine-readable reports

Use `--json` to write a JSON array with one object per target, or `--parseable`
to write tab-separated values (TSV) with a header. Both formats support the
same target patterns, `--all`, and sorting options as the default table.

```bash
gwf utilization --json > run-1.json
gwf utilization --parseable --all > run-1.tsv
```

JSON keys match the TSV column names. The report includes `target`, `status`,
and `cores`. The time and memory columns use the prefixes `allocated_` and
`used_` with `walltime_seconds`, `cpu_seconds`, and `memory_bytes`.
`walltime_percent`, `memory_percent`, and `cpu_percent` contain unrounded
percentages. Missing measurements appear as `null` in JSON and empty fields
in TSV. A report with no rows produces `[]` or just the TSV header.

The recommended way to install **gwf-utilization** is via [conda](https://docs.conda.io/), using the `micknudsen` channel:

```bash
conda install -c gwforg micknudsen::gwf-utilization
```
