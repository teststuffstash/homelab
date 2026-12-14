# Garage — self-hosted S3 object store

Garage (Deuxfleurs) is the in-cluster S3-compatible object store (ADR-031). It's the convergence
point for the sleep-tracking pipeline (ADR-045). Longhorn and CNPG backups do NOT land here — they
go to a separate single-node backup Garage outside Longhorn ([`longhorn-backup.md`](longhorn-backup.md)).

- **Deploy:** `argocd/platform/garage.yaml` (ArgoCD, since 2026-08-04 — FU-136; chart vendored at
  `argocd/charts/garage`; the version is the pin in `scripts/vendor-garage-chart.sh`). `tofu/garage.tf` keeps only the namespace, two
  Secrets and the VIP Service.
- **Access model: LAN-only.** In-cluster clients use the ClusterIP Service; LAN clients use
  `https://s3.teststuff.net` (OPNsense HAProxy → BGP VIP **192.168.40.16**:3900). No Cloudflare
  tunnel, no public LoadBalancer. Admin (3903) + RPC (3901) never leave the cluster.
- **Region:** `garage` (S3 clients must set this). **Addressing:** path-style.

> **rf=3 across three physical zones** (wk-metal-04 / m70s / `proxmox` = wk-02's passed-through NVMe, one pod each on replica-1
> `longhorn-local-xfs`) since 2026-09-07 (ADR-114; §Target architecture below). The bytes are data;
> the layout/config is code. (It began as a single-node rf=1 trial.)

## One-time layout bootstrap (after the first `tofu apply`)

Garage isn't usable straight from Helm — the single node has no layout (capacity role) yet. This is
a one-time **platform** step (cluster topology, not app data); run the `garage` CLI inside the pod
(binary is `/garage`; it reads `/etc/garage.toml`). Buckets/keys come later and are app-owned.

```sh
KC="--kubeconfig tofu/kubeconfig"
G="devbox run -- kubectl $KC -n garage exec -i garage-0 -- /garage"

# 1. Find the node id (the long hex before the zone column)
$G status

# 2. Give this single node a layout role, then commit it (v2 capacity is a size; live value
#    2026-10-31: 130.4 GiB per zone × 3 zones on longhorn-local-xfs, layout v5; v7 since 2026-12-09 — §Target architecture).
#    Use the node id from step 1. Verify flag names with `$G layout assign --help` (v2 syntax).
$G layout assign -z dc1 -c 140G <NODE_ID>
$G layout apply --version 1
$G status                      # should now show the node with capacity, no pending layout
```

That's all homelab does to Garage. **Buckets and keys are owned by the consuming application, not
by homelab** (ADR-074; pattern in `docs/patterns/app-owned-resources.md`) — the platform provides the *store*; each app provisions
the *buckets* it needs from its own repo. So `sleep-band` / `sleep-snore` are declared by the
**sleep-tracking app**, not here. See "Who provisions buckets" below.

### Who provisions buckets (app-owned — Crossplane, LIVE)

Isolation in Garage is by **separate buckets + keys** (no AWS-style prefix IAM — ADR-031), which
maps cleanly onto the per-app-repo model (ADR-004): an app declares its own buckets, write keys, and
permission grants, and consumes the generated key as a Secret **in its own namespace**. The platform
only provides the seam (the Garage admin API + a token).

The mechanism is **Crossplane `provider-terraform`** (ADR-076, live since 2026-06-17): the app
declares a `Workspace` CR (wrapping the `jkossis/garage` tofu provider) in its own repo, ArgoCD
syncs it, the provider reconciles in-cluster (admin token injected via ESO), and the generated key
is published to **Infisical** as the source of truth (ADR-062). Full recipe + conventions:
[`patterns/app-owned-resources.md`](patterns/app-owned-resources.md). Homelab does **not** create
app buckets or hold app keys.

## Verify (from the LAN)

```sh
aws --endpoint-url https://s3.teststuff.net --region garage \
    s3 ls                                   # lists buckets with the matching key in ~/.aws
# direct (no HAProxy): aws --endpoint-url http://192.168.40.16:3900 --region garage s3 ls
```

## OPNsense wiring (LAN HTTPS name)

`s3.teststuff.net` → VIP `192.168.40.16:3900`, same pattern as the other services
(`/opnsense-as-code`): Unbound host override + HAProxy reverse-proxy backend + ACME cert (DNS-01
Cloudflare). HAProxy must allow large request bodies / streaming for S3 uploads (no small
`timeout`/buffer caps).

## Notes / gotchas

- **Never expose 3903 (admin) or 3901 (RPC).** Admin has no auth boundary suited to the LAN; RPC is
  the inter-node trust channel (guarded by the rpc_secret, but keep it internal regardless).
- **rpc_secret** is pinned in tofu state (`random_id.garage_rpc`) so applies don't churn it.
- Chart is kept **chart-shaped** (homelab adds only the LoadBalancer Service); the ArgoCD
  re-point happened 2026-08-04 (FU-136).
- Updating Garage: Renovate bumps the tag pin in `scripts/vendor-garage-chart.sh` and the script
  rebuilds the vendored chart on that branch (`argocd/charts/garage/VENDORED.md`;
  [`dependency-upgrades.md`](dependency-upgrades.md) class 20). How a bump rolls: [§Upgrading](#upgrading). The backup LXC
  ([`longhorn-backup.md`](longhorn-backup.md)) rides the same PR: the script also rewrites its
  `garage_version` + `garage_sha256`, `--verify` in `ci` reds a split, the management box applies
  its play on merge (`apply_ansible.garage_backup`) and `GarageBackupVersionSkew` reads what it runs
  ([`dependency-upgrades.md`](dependency-upgrades.md) class 19).

## Durability — what actually stands between you and losing all of it

Measured 2026-08-04, because "can I afford to lose this?" deserves numbers rather than a shrug.

**~63.7 GB across 12 buckets**, and the shape matters more than the total: `ert-snapshots` is 60.4
GB / 252k objects of it. Everything else together is ~3.3 GB, and the part that is genuinely
irreplaceable is small: `agent-transcripts` (491 MB, the loop's own observability record) and the
`sleep-*` buckets (27.5 MB of real personal data). `allure-reports` and `oracle-specs` regenerate
from CI and from `specs/` in the stack repos; `loki` chunks self-expire at 30 days (the 7-day figure is the query horizon, not retention).

**⚠ `ert-snapshots` is NOT the cheap-to-lose bucket this section called it until 2026-08-25.** The
old reading — "the oracle-fleet ingestion re-downloads its source zip, so losing it costs a long
re-ingest, not data" — is true about the *bytes* and wrong about the *asset*. Re-ingesting fetches
**today's** register, so it produces a current corpus and destroys the only thing a stale one is
good for: the delta job (oracle-fleet `specs/ingestion/riigiteataja-delta.md`) updates a base
corpus in place, and testing it needs a base that has genuinely aged. The 2026-07-12 ingest is that
base, and it is not re-creatable at any price — re-download moves the window, it does not restore
it (operator, 2026-08-25). Nor is the published ghcr `ert-corpus` image a substitute: `resolve_base`
needs `latest.json`, the `build/` + `publish/` step manifests and the whole `parsed/` set, none of
which ride in the image. Treat this bucket as **irreplaceable while an un-run delta window is open**,
and as production data outright once the oracle stack serves traffic.

**What protects it (the single-node era, before 2026-09-07):** Garage ran `replication_factor = 1` on a single node, so *all* redundancy
was Longhorn's (2 replicas per volume); since the rf=3 build-out it is Garage's own (§Target architecture). Replica PLACEMENT is owned by
[`storage-ledger.md`](storage-ledger.md) §tier fence (the 2026-08-04 placement recorded here was
invalidated by the 2026-08-07 `diskSelector` stamping — read the ledger, not a dated copy).

**What does not protect it:** nothing backs Garage *out*. FU-013 backs other things *into* it. The
sharp edge is the **meta volume** — LMDB on `longhorn`, tiny next to the data, and losing it makes
the ~60 GB of blocks unreadable. *(Single-node era — since 2026-09-07 each zone carries its own 30Gi
meta volume on `longhorn-local-xfs`, §Target architecture.)* **30Gi with `numberOfReplicas: 1` (wk-02) since 2026-08-25**: it
was 10Gi/2 replicas until the Tier-3 restore filled it, and the `std` tier had no disk that could
take a second grown replica (hp-01 sits below Longhorn's 25% floor), so redundancy was traded for
the headroom to finish. Both halves come back with the ADR-114 build-out — **FU-137**. The
2026-08-25 env rebuild below took the DB from 18.1 GiB to 1.6 GiB (6% of the volume), which
briefly widened FU-137's options — a second replica would not have needed a disk able to hold
30Gi of mostly leaked pages. ⚠ **That window has closed: the volume was back at 80% by
2026-09-06** (25.36 GB live against a 3.95 GB compacted snapshot — 84% leaked pages again), so
size the second replica against the live figure, not the post-rebuild one. Why it recurs and
what actually ends it: §Metadata reclamation below.

Two consequences worth holding:

- `scripts/garage-backup.sh` (`devbox run garage-backup`) pulls every non-excluded bucket to
  `backups/garage/` (gitignored) and **verifies object counts against Garage**, refusing to call a
  short copy a backup. It copies **objects, not volumes**, on purpose: an object copy survives a
  metadata loss, a block-level snapshot does not. Offsite (AWS/Civo) is the real answer — **FU-137**.
- Garage durability is now load-bearing for **tofu state** too (FU-012 put three roots there). Those
  additionally have timestamped copies in `~/.claude/homelab-tofu-state-backups/`.

**The sharp edge fired 2026-08-24** — the meta LMDB came back empty-tabled after a pve
thin-pool freeze ([incident](incidents/2026-08-24-pve-thin-pool-garage-meta-wipe.md)); the
Aug-04 object copy was the restore source. Hardening now live: `metadata_fsync = true` (the
default FALSE runs LMDB `MDB_NOSYNC` — documented corruption-prone on unclean shutdown),
`metadata_auto_snapshot_interval = 6h`, snapshots on the data volume
(`metadata_snapshots_dir` — they need up to 4× the DB size). **Recovery recipe** (garagehq
"Recovering from failures" Scenario 3, rf=1 flavor — the snapshot interval is a hard loss
window): stop Garage, `mv db.lmdb db.lmdb.bak && cp -r /mnt/data/meta_snapshots/<latest> db.lmdb`,
restart, `garage repair -a --yes tables`.

> ⚠ **`<latest>` is a trap: a snapshot in progress has the same name shape as a finished one.**
> Copying one mid-write yielded 203,744 objects with **zero** version rows against ~465k live.
> Whatever you restore, **carve it first**
> ([`scripts/garage-forensics/`](../scripts/garage-forensics/README.md) parses an LMDB file
> offline) and compare its object count to `garage stats` before putting it in place.

**Why it failed, and what it took to fix (FU-184, resolved 2026-08-25).** From its install on
2026-08-24 the snapshot worker failed *every* attempt with `MDB_INCOMPATIBLE` — 161 empty
directories, not one usable snapshot, while the recipe above quietly assumed otherwise. Garage
snapshots with `copy_to_path(CompactionOption::Enabled)`, i.e. `mdb_env_copy2(…, MDB_CP_COMPACT)`,
which LMDB documents as *"currently fails if the environment has suffered a page leak"* and
enforces by arithmetic:

```c
rc = mdb_env_cwalk(&my, &root, 0);
if (rc == MDB_SUCCESS && root != new_root)
    rc = MDB_INCOMPATIBLE;   /* page leak or corrupt DB */
```

It predicts the compacted root as `next_pgno - 1 - freecount` and so **refuses any env whose pages
are neither reachable nor on the freelist**. The 2026-08-24 wipe left exactly that — it emptied
every table while leaving their pages allocated and off the freelist, which is also the very
property that made the forensic carve possible. `data.mdb` was 4,745,586 pages holding ~550k live
ones: 18.1 GiB of file for ~1.6 GiB of data, growing forever, since leaked pages are never reused.
Normal reads and writes tolerate all of it (543k objects were written through this DB on 08-25);
only the compacting walk renumbers every page, so it is the one operation that trips. Ruled out
along the way, so nobody re-walks them: binary/DB version mismatch, architecture mismatch and a
corrupt pairing all fail at `mdb_env_open` instead, and stock `lmdb-utils` cannot even open the
file (`MDB_VERSION_MISMATCH` — heed links LMDB master3), so Debian's `mdb_copy` is no way out.

The same damage had also put **8 freelist records into the *main* database**, keyed by raw txnid.
They sort after all 67 tree names, which is why each attempt walked the whole store, wrote
~2.28 GB, and only then died — and why `garage convert-db` dies earlier still, decoding main-DB
keys as UTF-8 before it does anything else.

**The fix is a rebuild by insertion.** No copy tool can do it (the copy is what the leak
disqualifies) and `convert-db` refuses `lmdb`→`lmdb` outright — *"input and output database engine
must differ"* — so [`scripts/garage-forensics/lmdb-rebuild.py`](../scripts/garage-forensics/README.md)
re-inserts every tree in key order, skipping the junk keys, and then takes the compacting copy,
which now succeeds and is itself the proof the belt works. Run 2026-08-25: **18.10 GiB → 1.57
GiB**, 67 trees / 4,279,175 entries verified exact, every bucket's object count unchanged. A fresh
environment is also small enough to re-place with two replicas, so it feeds the ADR-114 build-out
rather than competing with it. Two notes for the next time:

- **Do it on a host copy, not in a pod against the volume.** The rebuild reads ~550k *scattered*
  4 KiB pages; over a network-attached Longhorn volume that ran at ~0.3 MB/s (≈90 min projected),
  while a sequential `cat` of the same file moves at ~100 MB/s. Copy out, rebuild locally, push
  the small result back — ~20 min of downtime, most of it the two transfers.
- **A working snapshot needs headroom the container did not have.** Once the env was healthy the
  copy finished in ~15 s instead of ~11 min, and that burst of page cache blew Garage's 512Mi
  limit — the first successful-shaped attempt OOM-killed the container. The limit is 2Gi now
  ([`argocd/platform/garage.yaml`](../argocd/platform/garage.yaml)); a snapshot that suddenly gets
  *fast* is what makes an old limit too small.

**What an OBJECT-COPY restore resets: every lifecycle clock.** The 2026-08-24/25 restore re-wrote
every object, so every object's timestamp is 2026-08-25 and every `Expiration: Days` rule counts
from there — `allure-reports`' 30-day rule on `runs/` (stored, Enabled, worker completing daily)
deletes nothing before ~2026-09-24, which oracle-fleet#547 read as "the rule is a no-op" (it is
not; the run-id age and the object age diverged by the restore). Expect it after any restore.

**What a metadata restore does NOT bring back: grants.** Bucket↔key permissions live in the same
metadata as everything else, and the recovery path only replays what something *declares*. App
buckets and keys are declared in Crossplane `Workspace` CRs (ADR-076,
[`patterns/app-owned-resources.md`](patterns/app-owned-resources.md)), which recreate bucket + key
+ grant together — those self-heal. The **hand-made operational keys do not**: `garage key import`
restores an id/secret so cached credentials keep working, and restores no permissions with it.
That is how `homelab-browse` (the `scripts/garage-s3.sh` browse key) spent 24h after the
2026-08-24 wipe authenticating perfectly and refusing every bucket. Tell the two failures apart —
`Operation is not allowed for this key` is a missing GRANT, `No such key` is a stale key ID in a
consumer that has not been restarted. After any metadata restore, sweep both:

```sh
G="devbox run -- kubectl --kubeconfig tofu/kubeconfig -n garage exec garage-0 -c garage -- /garage"
$G key list                       # then `$G key info <id>` per key. VERIFIED 2026-08-25 against a
                                  # throwaway key: an ungranted key still PRINTS the
                                  # "BUCKETS FOR THIS KEY" header and its column row — what is
                                  # missing is any row under it. Match on rows, not the header.
$G bucket allow --read <bucket> --key homelab-browse
```

**And a THIRD consumer class the sweep must cover: COPIED credentials (found 2026-08-26, the
oracle-fleet allure-publish failures).** In-cluster consumers read Crossplane connection Secrets
and self-heal when a key is re-created; a **GitHub Actions secret holds a copy**, which no
reconcile can reach — after the 08-24 rebuild the copy authenticated against a re-created key
world and got `Insufficient permissions` on every write, while the live `allure-reports-writer`
credentials worked perfectly through the same endpoint (probed). GitHub secrets are write-only,
so the fix is always rotation, host-side. **The copy-holder mapping lives as CODE in
[`scripts/github-secrets-sync.sh`](../scripts/github-secrets-sync.sh)** (one home — never
re-derive it): after any metadata restore, `devbox run github-secrets-sync` on the host
re-syncs every mapped copy from the connection Secrets;
`devbox run github-secrets-sync -- --check` (jail-safe) inventories the mapping and probes the
cluster side.

**When there is no snapshot and no backup covering the window**, the objects are still recoverable:
blocks are content-addressed and only a *manual* `garage repair blocks` reaps orphans, and LMDB's
copy-on-write leaves the emptied tables' pages readable in a frozen volume layer. That carve
recovered the whole Aug-4→24 delta on incident day —
[`scripts/garage-forensics/`](../scripts/garage-forensics/README.md) is the method and the tooling.
Its first instruction is the one with a deadline: **freeze the evidence and do not run
`garage repair blocks`** until the carve is done.

## Target architecture — rf=3 across physical zones (ADR-114, BUILT; third zone met 2026-09-07)

> ⚠ **Amended 2026-09-07 — the STORAGE BACKING below is retired; everything else stands.**
> `replication_factor = 3` across physical zones, and "storage is not the replication layer", are
> current. **"Node-local XFS — Longhorn drops out of the Garage data path entirely" is NOT** —
> Garage runs on **Longhorn replica-1** (measured; the engine tax is ~10× in ratio and one to two
> orders of magnitude under what this workload pulls). Placement is a per-workload measured call
> now, not a decree: [`storage-ledger.md`](storage-ledger.md) §2026-09-07 carries the numbers and
> the ruling. Practical consequence: **wk-metal-01 and wk-metal-04 need no reinstall.** The
> build-out was executed 2026-09-07 — §The build-out below is the recipe as run; the measured
> numbers (resync cost, the FU-137 rotation input) are in the ledger §2026-09-07.

**Grounding** — the upstream pages this design was read against (2026-08-24; before any
substantial change here, read them all — they are what changed the outcome):

- [configuration reference](https://garagehq.deuxfleurs.fr/documentation/reference-manual/configuration/) —
  `metadata_fsync=false` default = LMDB `MDB_NOSYNC` (the wipe mechanism); rf=1 "test
  deployments" only; snapshot sizing (4× DB); SQLite as the single-node alternative.
- [recovering from failures](https://garagehq.deuxfleurs.fr/documentation/operations/recovering/) —
  every recovery path assumes a pre-armed belt or rf ≥ 2; Scenario-3 snapshot restore is our
  runbook recipe; rf=1 makes the snapshot interval a hard loss window.
- [durability & repairs](https://garagehq.deuxfleurs.fr/documentation/operations/durability-repairs/) —
  scrub is verify-only; `repair blocks` is the only orphan reaper (manual); native snapshots
  are the clean kind vs fs-level.
- [real-world deployment](https://garagehq.deuxfleurs.fr/documentation/cookbook/real-world/) —
  zones as failure domains, capacity balancing (usable = smallest zone), XFS-not-EXT4 for
  data, meta on SSD, "LMDB + snapshots or switch to Sqlite".
- [cluster layout](https://garagehq.deuxfleurs.fr/documentation/operations/layout/) — layout =
  versioned staged changes (plan/apply-shaped); apply once per version, one RPC host; the
  algorithm minimizes movement, capacity values steer distribution.

The single-node posture above was retired (2026-09-07): **`replication_factor = 3`, one Garage instance
per physical failure domain,** ~~node-local XFS storage — Longhorn drops out of the Garage data
path entirely~~ **on Longhorn replica-1** (see the amendment banner at the top of this section —
engines replicate; storage stores singles — the same ruling moves CNPG to
replica-1 storage + *required* zone anti-affinity). Zones come from `machines.yaml`'s `zone`
field → `topology.kubernetes.io/zone`: physical box = zone, every pve-pool VM = `proxmox`.

- **Layout:** `wk-metal-04` (its 256G 7600p `intel1` since the 2026-09-09 rotation — it was the
  500G SATA at build-out), **`m70s`** (the real third zone since 2026-09-07; its dedicated 256G
  `pm961` since the 2026-12-08 rotation — the 512G Micron 2300 before), and — since the 2026-12-09
  rotation — **`proxmox`**, which is wk-02 alone: the second 256G 7600p `intel0`, passed through
  from pve's x16 slot (the zone was `wk-metal-01`'s 500G MX500 until then; the affinity ANDs the
  node label `homelab.io/garage-disk` onto the zone, so no other pve VM qualifies).
  Losing any one zone keeps quorum (2/3, reads+writes continue). Capacity 140G/zone at
  build-out, 130.4 GiB/zone since (layout v7 since 2026-12-09 — [ledger](storage-ledger.md) §2026-12-08/09),
  balanced (usable = smallest zone); the reclaimed footprint is Garage's own old
  `longhorn-bulk` 150Gi×2 + the 30Gi std meta volume, freed when the last pre-build-out pod
  rotated onto the new class.
- **Storage:** each pod's two PVCs on **`longhorn-local-xfs`** (`tofu/longhorn.tf`: replica 1,
  `fsType: xfs`, `strict-local`, `WaitForFirstConsumer`, no diskSelector — the pod's zone
  affinity in [`argocd/platform/garage.yaml`](../argocd/platform/garage.yaml) is the NODE fence.
  The DISK fence is the Longhorn tag `garage` on the zone disks plus `diskSelector: [garage]` on
  the six volume CRs (`scripts/longhorn-tag-disks.sh`, re-run after a rotation): garage-0 on
  wk-metal-04 `intel1`, garage-1 on m70s `pm961` and garage-2 on wk-02 `intel0`, each alone on its
  disk ([ledger](storage-ledger.md) §2026-12-08/09). One pod per zone by required anti-affinity on
  `topology.kubernetes.io/zone`; a pod whose node is down stays Pending rather than following a
  reschedule into another zone, which is what keeps `layout assign -z` true.
- **Layout ops discipline** (garagehq layout doc): stage assigns, review `layout show`, ONE
  `layout apply --version N` against ONE RPC host; never reuse a version number.
- **Engine:** LMDB stays — upstream recommends it for rf ≥ 2; metadata corruption on one node
  becomes `delete + garage repair tables` (resync from peers), not an incident. fsync +
  snapshots stay as belts.
- **Backup contracts to the logical-deletion class** (Garage has no S3 object versioning — a
  write key can delete irreversibly and replication propagates it): in-cluster CronJob syncing
  objects to a std-tier Longhorn PVC (not the Garage zones), pushgateway-alerted. No manual
  step, no external creds. Offsite stays parked (FU-137).

### The build-out — rf 1 → 3 on a live single node (executed 2026-09-07)

Upstream's own words ([configuration reference](https://garagehq.deuxfleurs.fr/documentation/reference-manual/configuration/),
`replication_factor`): *"technically possible … a dangerous operation that is not officially
supported … shut down your cluster entirely, delete the `cluster_layout` files in the meta
directories of all your nodes, update all your configuration files with the new
`replication_factor`, restart your cluster, and then create a new layout with all the nodes you
want to keep … data might temporarily appear unavailable … recommended to shut down public
access while rebalancing is in progress."* There is no layout-history safety net for this
step (v1's "serve from the old layout until the new one is synced" needs an old layout, and rf
lives in it), so the recipe below is that paragraph made concrete for one node → three, plus the
two things upstream leaves to you: what the StatefulSet does, and where reads go while the new
nodes are empty.

**Why reads need pinning.** In `consistent` mode a table read asks the three replica nodes,
takes the first two answers (local node first, then by ping) and CRDT-merges them. A request that
lands on an empty new pod and whose second answer is the *other* empty pod returns not-found for
an object that exists on the original — a transient 404, not a loss. Block reads are safe (a miss
falls through to the next holder). So until `repair tables` has converged, the S3 VIP selects the
original pod only.

1. **Prep, all reversible:** register the zone disks (`scripts/longhorn-tag-disks.sh`), create the
   class (`tofu apply -target=kubernetes_storage_class.longhorn_local_xfs`), widen the kubelet
   imageGC floor on the non-kata zone node (every metal node carries it since 2026-12-10 — metal.tf).
2. **Fresh belt:** `garage meta snapshot` (verify a finished snapshot, carved — §Durability).
   Re-read the meta volume's free bytes; the original must not hit 100 % mid-migration.
3. **Pin reads to the original:** `kubectl -n garage patch svc garage-s3 -p
   '{"spec":{"selector":{"statefulset.kubernetes.io/pod-name":"garage-0"}}}'` (tofu-owned; the
   drift is deliberate and reverted in step 9). In-cluster consumers use the chart's ClusterIP
   `garage`, which ArgoCD self-heals — its window is accepted: every in-cluster consumer retries
   (Loki, Argo artifacts, transcripts-sync, the registry's pulls).
4. **Merge the values** ([`garage.yaml`](../argocd/platform/garage.yaml): rf 3, replicas 3, new
   templates, affinity/tolerations). ArgoCD's sync updates the ConfigMap and **fails on the
   StatefulSet** (immutable templates) — expected; the running pod reads config only at start.
5. **Delete the layout file, then the StatefulSet, then the pod — in that order:** a helper pod on
   the SAME node (Longhorn RWO admits a second pod per node) `rm /meta/cluster_layout`
   (`node_key*`, `db.lmdb`, `data_layout` stay); `kubectl delete sts garage --cascade=orphan`;
   `kubectl delete pod garage-0`. Downtime starts here. ArgoCD's selfHeal sees the missing
   StatefulSet and re-creates it from the new values: garage-0 comes back with rf=3 and no layout
   (old PVCs adopted), then garage-1, garage-2 on fresh XFS volumes. Order matters: a pod that
   starts with rf=3 while the old one still gossips an rf=1 layout gets a layout it must refuse.
6. **New layout, one RPC host:** on garage-0, `layout assign <id> -z <zone> -c 140G` ×3 (zone =
   the node each pod actually landed on — `kubectl get pod -o wide`), `layout show`, ONE
   `layout apply --version 1`. Serving resumes.
7. **Sync — and what the Garage-native path actually did here.** `garage repair -a --yes tables`
   + `repair -a --yes blocks` is the supported shape, and it was started. Measured against THIS
   source it was hopeless: garage-0 still rode its pre-build-out volumes, so its 26 GB leaked LMDB
   was a **network-attached** Longhorn volume (pod on wk-metal-04, replica on wk-02) and every
   Merkle walk and refcount lookup was a scattered 4 KiB page fault over the wire — ~3,000 table
   items/min (35 h for 3.2M items × 2 peers) and block pushes at 0.5–12/s (days at that pace). Raising
   `resync-worker-count` to 8 / `resync-tranquility` 0 (`garage worker set -a …`) did not move it:
   the ceiling was garage-0's page faults, not worker count. **What worked, and is the recipe now
   (both shapes are upstream-sanctioned):**
   - *Metadata:* seed each new pod's meta volume from garage-0's latest **finished** compacted
     snapshot — the Scenario-3 restore, aimed at a peer instead of the same node (cordon the zone
     node, delete the pod so it parks Pending, same-node helper pod streams `db.lmdb/data.mdb` in
     over `nc` pod-to-pod — 4.1 GB in 38 s; `kubectl exec -i` broke at the API server on a 4 GB
     stdin — verify md5, uncordon). The node starts with the full tables; the Merkle sync then
     reconciles only the ~1.5 h delta, in seconds. **A snapshot is finished when its `db.lmdb` is
     the size of the previous finished one and its mtime is old** — the 20:21Z one was 2.3 GB, killed
     by the flip's restart, and would have been a corrupt seed. That hand recipe is now the
     **[peer seed](glossary.md)** of §The loop as built (a script + the init container, no cordon
     dance), and step 8 runs it on every zone rotation.
   - *Blocks:* blocks are content-addressed files, so stream the data dir (`tar | nc`, excluding
     `meta_snapshots/`, `lost+found`, `garage-marker`) from a read-only same-node mount of the
     source volume into the new pod's data volume **while the new pod runs** — Garage's resync
     finds the files present, verifies, and drains its queue at ~250 blocks/s instead of fetching.
     Torn or wrong files are caught by the hash check on read and re-fetched. 68 GB / 558k files in
     37 min ≈ 31 MB/s average here off the SA400 source (an early 3-minute sample read 28 MB/s). Throttle the SOURCE node's own push first (`worker set resync-worker-count 1`,
     `resync-tranquility 10` on garage-0) — its pushes were what starved its RPC handling.
   - **The block seed is a one-time bootstrap, not the loop's mechanism:** it was needed for the
     FIRST new zone only, because the only source was the network-attached original. Once garage-1
     was complete (local meta + blocks), garage-2 synced from it **natively** at ~155 blocks/s
     (~19 MB/s, 559k blocks in ~1 h) with no helper — which is the resync figure the rotation loop
     runs on (ledger). A rotated zone's **blocks** therefore come natively from its two healthy
     peers (`repair blocks`). Its **metadata** does not: a native table sync was the limiter of
     every rotation that skipped the seed (2026-12-09: ~110 min of 4 KiB synced writes, 158.6 GB
     written for a 2.3 GB env — [ledger](storage-ledger.md) §2026-12-08/09), so step 8 seeds it
     from a peer first and `repair tables` only reconciles the delta.
   - The `repair tables/blocks` launch stays: it is what makes a seeded node verify itself.
   Converge = `garage stats -a` item counts equal across nodes and every resync queue at 0.
8. **Rotate the original onto the new class** (= the first rotation, run for real, 22:21Z): unpin
   the VIP FIRST (step 9 — the pinned pod is the one about to be wiped), then delete `pod/garage-0`
   + `pvc/meta-garage-0` + `pvc/data-garage-0`; the StatefulSet re-creates all three on
   `longhorn-local-xfs` — **after every helper pod holding the old PVC is gone** (pvc-protection
   held `data-garage-0` Terminating for 6 min behind the read-only source helper, and the
   StatefulSet will not create the pod while its claim is terminating). Quorum served throughout
   (2/3). **Seed the new meta volume from a peer around that delete** (§The loop as built → Peer
   seed): `bash scripts/garage-meta-seed.sh order garage-N garage-K` BEFORE the claims go (K = a
   healthy peer whose last snapshot finished ≥10 min ago — take a fresh `garage meta snapshot` on
   it early in the window), then `… send garage-N` once the new pod is in `Init`. A `SEED-FAIL`
   changes nothing below: the pod starts empty and the native sync does the whole job, as on every
   rotation before 2026-12. The node identity is gone with the meta volume, so it is a new node id: `layout assign
   <new> -z <zone> -c 140G`, `layout remove <old>`, `apply --version 2` — **assign and remove in
   ONE layout version**, never the remove first (a seeded node outside every storage set would try
   to offload its tables; §The loop as built), then
   `layout skip-dead-nodes --version 2` and, once the two live peers' own v2 sync is done,
   `--allow-missing-data` for the dead id (its data was verified present on both peers first);
   `layout history` then shows one live version. `repair tables` + `repair blocks` on the new pod
   then verify the seed, reconcile the metadata delta and pull the blocks from its two peers — the
   ledger has the rates. On the second run (2026-09-09,
   onto the 7600p) the dead id needed no forcing: `skip-dead-nodes` right after `apply` bumped its
   Ack, and once both live peers had synced v3 (≈4 h, the object table the long pole) the layout
   collapsed to one live version on its own. Until then `/health` says "some storage nodes are
   unavailable" — the degraded belts fire for the whole resync by design; the SLO availability
   (HTTP 200) does not.
   - ⚠ **The rebuilding node must not be in the S3 client path — that, not the worker count, is
     the lever.** On the third run (2026-09-12, m70s) `resync-worker-count 8` /
     `resync-tranquility 0` held the node at **79–86 % busy (peak 90 %, never 95 %+)** and the
     resync finished in 2 h 09 min. The damage was not the saturation: it was that garage-1 stayed
     in `garage-s3`/`garage` endpoints and **coordinated 17 % of client requests** while starved —
     p99 on that pod 4.86 s → 6.94 s, while garage-0/garage-2 held 0.07–0.59 s (per-pod figures in
     the ledger row). Its REPLICA role is tolerant by contrast: at rf=3 a write needs 2 acks of 3,
     so peers never wait for the rebuilding node.
     So: **pull the pod out of the client path first, then give the resync the whole box** — a
     saturated node that serves nobody converges sooner, which is the shorter exposure. Size
     workers down only while the pod is still serving clients (keep `100 - idle` under ~80 % then).
     Every pod carries `garage.teststuff.net/serve-s3: "true"` from the chart's pod template, and
     **only the two client Services select on it** (`garage-s3`, the LAN VIP in `tofu/garage.tf`,
     and the chart's in-cluster `garage` ClusterIP). The headless Service (peer RPC) and the
     metrics Service do not, so a drained pod stays a full peer, keeps its replica role and keeps
     being scraped:

     ```bash
     K="kubectl --kubeconfig tofu/kubeconfig -n garage"
     # PRECHECK — the one-pod-out invariant. Refuse unless every OTHER pod is labelled and Ready.
     $K get pods -l app.kubernetes.io/name=garage \
       -o custom-columns=POD:.metadata.name,SERVE:.metadata.labels.garage\.teststuff\.net/serve-s3,READY:.status.containerStatuses[0].ready
     $K label pod garage-N garage.teststuff.net/serve-s3-          # out of the client path
     $K get endpointslices -l kubernetes.io/service-name=garage-s3 \
       -o jsonpath='{range .items[*].endpoints[*]}{.targetRef.name}{" "}{end}{"\n"}'   # verify: 2 pods
     # … repair tables / repair blocks … converge …
     $K label pod garage-N garage.teststuff.net/serve-s3=true      # back in, verify 3 pods
     ```

     Seat-driven on purpose (operator, 2026-09-12): a rotation is rare and deliberate, so the
     exclusion lives in one pair of hands with the precheck above. It must NEVER become a
     readiness probe — that is per-node logic, and several lagging nodes would each pull themselves
     out at once and empty the Service. If it is ever automated, it copies the metadata loop's
     shape (single actor, ConfigMap lock, all-nodes health gate) with a hard one-pod-out invariant.
     A pod re-created by the StatefulSet comes back labelled, so remove the label AFTER the new pod
     is Running, and note the restore is what ends the window.
     Residual exposure, deliberately not solved: CO-TENANT workloads on the same box (m70s also
     runs loki-0, the eventbus and the sensor Deployments) still feel a saturated node. `kubectl
     cordon` + moving the noisy neighbours would address it; not built, and not needed for Garage's
     own clients.
   - **Reset the workers when the resync ends.** They persist on the pod, and a zone left on
     build-out settings is a standing tax on every later write (sighted 2026-09-08: all three pods
     were still on the build-out's 8/0 weeks later).
9. **Unpin:** `tofu apply -target=kubernetes_service.garage_s3_lb` restores the selector.
10. **Verify** end to end from the LAN (`aws s3 ls`, a PUT+GET), `garage status`/`layout show`
    (3 nodes, 3 zones, `Zone redundancy: maximum`), Crossplane buckets still Ready, and every
    prior-key consumer still authenticating — the §Durability grant sweep does not apply (no
    metadata was restored, it moved).

### SLO — service level objectives (FU-093, 2026-09-09)

**Objectives** (measured 2026-09-09 post-rotation, **recorded in the dashboard** — ⚠ those were
5-minute and 1-hour reads; **the 30-day reads on 2026-09-10 say otherwise**: availability per pod
garage-1 99.90 %, garage-0 98.0 %, garage-2 98.1 % against ≥ 99.95 %; error ratio 0.039 %
(inside); 24 h-wide p99 read 4.1 s and list 10.3 s, both outside, because they fold in the 08:25Z
release event that the 5-minute panel forgets. `garage:cluster_health:availability_ratio_30d` and
`garage:s3_server_error_ratio:30d` are recorded since #1588; no error-budget alert yet — the
breach is the laptop zone, FU-137's pointer):

- **Availability:** ≥99.95% uptime (measured: 99.95% request-level, 99.87% scrape-level since 2026-08-28 when rf=3 opened)
- **Error ratio:** <0.1% over 30 days (500/503 servers errors only; 4xx are client errors)
- **Latency by operation class:**
  - Read (`GetObject`, `HeadObject`): p99 <2 s (measured: 0.4 s)
  - Write (`PutObject`, `UploadPart`, `CompleteMultipartUpload`, `DeleteObject`): p99 <10 s (measured: 4.6 s)
  - List (`ListObjectsV2`, `ListParts`): p99 <5 s (measured: 1.5 s)

**Dashboard:** [Grafana Garage SLO dashboard](https://grafana.teststuff.net/d/garage-slo/) — updated every 30 s, 1h rolling window. Panels: availability per pod, S3 request rate by endpoint, error ratio, latency percentiles by class, per-pod volume utilization (with 80% alert threshold), table sizes, queue backlogs, RPC timeouts, and the metadata rotation loop status (via pushgateway).
**Companion:** [upstream's own dashboard](https://grafana.teststuff.net/d/garage-upstream/) (vendored
2026-09-09 from the Garage repo's `script/telemetry/`, datasource + `job` label edited) — the raw
rates the SLO view folds away: disk I/O bytes, S3/web/RPC request rates, errors by status code,
the resync/GC/Merkle queues, errored blocks. "Is Garage doing anything right now" reads there;
neither has a bucket label — Garage's exporter carries none (per-bucket latency is a
client-side measurement).

**Recording rules** (`argocd/resources/garage-alerts/prometheusrule.yaml`, group `garage-slo`):
- `garage:s3_requests:rate5m` — request rate by endpoint
- `garage:s3_server_error_ratio:rate5m` — error ratio by endpoint
- `garage:s3_latency_seconds:p99_5m` / `:p50_5m` — latency percentiles by endpoint
- `garage:cluster_health:availability_ratio_1h` — SERVING per pod: share of the hour `/health` answered HTTP 200 (Garage's own quorum signal; Degraded serves and counts as available — a node down is the `GarageClusterDegraded`/`Flapping` belts' business, which read the same probe's "fully operational" regex instead)
- `garage:meta_volume_used_ratio` / `:data_volume_used_ratio` — volume utilization per pod

### 4 KiB range reads — the measured ceiling (2026-09-21)

The oracle ERT parser's 42.2 GB ZIP exercises **4 KiB logical reads through S3 Range GETs**. A
pre-maintenance run held at **9.4–9.7 parsed members/s** through later Garage-node restarts; the
comparable clean 10:35Z five-minute window was 9.0 `GetObject`/s at 79.5 ms mean handler time.
This is not a saturated CPU, disk, NIC, or Longhorn path. It is Garage's per-request metadata
shape:

| Stage (`garage-2`, clean 5m window) | Mean |
|---|---:|
| object-table quorum lookup | 7.1 ms |
| version-table quorum lookup | 72.5 ms |
| whole S3 handler, before the streamed body | 79.5 ms |
| subsequent block read | 3.3 ms |

The object has about **40,223 × 1 MiB Garage blocks**. Garage v2.3.0 stores the complete block map
in one Version-table entry; every 4 KiB Range GET in `consistent` mode reads two copies (RF=3 read
quorum 2), decodes them and CRDT-merges them before locating the intersecting block. In the clean
window the local Version RPC was 4.5 ms, the healthy remote RPC 49–55 ms, and decode/merge after
the replies accounted for the remaining ≈18–23 ms. Network accounting independently sizes the
remote Version response: 28.6 MB/s received minus 9.34 MB/s of block data, divided by 9.24 remote
lookups/s, is **≈2.1 MB of metadata per GET**. This is serial request latency, not resource
saturation: Garage used 0.46 core and the NIC received 28.6 MB/s.

Longhorn is not the lever for this read shape. In the same window `meta-garage-2` did 46 read IOPS
at 188 KiB/s and 0.313 ms/read; the remote peers' meta volumes did 0 and 4 IOPS, showing that their
repeated Version entry was page-cached. Even pessimistically serializing `garage-2`'s roughly five
Longhorn reads per GET gives ≈1.6 ms/request. Its instance-manager used 0.068 core, had no CPU
limit, the data PVCs showed no local reads, and the busiest physical disk was 3.7 %. Raw XFS may
still reduce the separately measured write/fsync and resync engine tax, but would not materially
move this 4 KiB Range GET ceiling. `longhorn-manager` throttling is also unrelated: the manager is
the attach/reconcile plane; the unlimited instance-manager carries I/O.

**Ruling:** accept these as the Garage v2.3.0/RF=3-consistent numbers; do no further Garage or
platform tuning for this workload. In particular, do not trade away read-after-write consistency,
re-cut storage onto raw XFS, or change the global block size for it. If this access pattern must be
faster, either use an S3 implementation with faster small-range reads or change oracle-fleet to
coalesce/cache its ZIP reads. There is deliberately no homelab follow-up for the accepted limit.

### Belts — what alerts on the rf=3 store (2026-09-09)

Symptoms, not guessed causes; each names where to read next. In
[`garage-alerts/`](../argocd/resources/garage-alerts/) unless said otherwise:

- **`GarageDiskFillingUp`** — a pod's data or metadata volume >80 % for 30m, per pod (at rf=3
  one pod's metadata fill = rotate that zone, §Metadata reclamation; the loop clears it).
- **`GarageTableEmpty`** / **`GarageAdminMetricsAbsent`** — the wipe detector and its blindness
  belt (the 2026-08-24 class).
- **`GarageClusterDegraded`** / **`GarageClusterFlapping`** / **`GaragePeerRpcTimeouts`** — a
  storage node off the RPC mesh: sustained (10m), minutes-per-hour (≥5/60), and the observer's
  own timeout counter. Source: the `garage-health` blackbox Probe
  ([`blackbox.yaml`](../argocd/resources/blackbox/blackbox.yaml)) hitting each pod's
  unauthenticated `/health`, whose body says "some storage nodes are unavailable" while its
  status stays 200. Added after 2026-09-08, when garage-0 dropped off the mesh hourly for three
  days with nothing Garage-shaped firing (ledger §The SA400 zone under rf=3 load).
- **`GarageZoneDegraded`** — `min(cluster_healthy) == 0` for 5m: a partition is missing a
  replica, so Garage serves on quorum (2 of 3 zones) and one more zone loss stops writes. Catches
  the ~10-minute zone absences `GarageClusterDegraded`'s ≥15 min window lets through.
- **`GarageBucketQuotaNear`** / **`GarageBucketGaugesStale`** — a bucket over 80 % of its
  `max_size` for 30m (the quota sum: [ledger](storage-ledger.md) §Garage bucket quotas), and the
  rotation CronJob's pushed bucket gauges older than an hour or absent.
- **`GarageTableGcBacklog`** — >500k GC items parked on a pod for **26h** (was 2h until #1588):
  deletions are not propagating (each tombstone must reach every replica — an unreachable peer
  parks the queue; garage-2 held 1.77 M through the 2026-09-08 stall and drained at ~130k/h after
  the rotation). **Why 26h:** Garage keeps every tombstone for `TABLE_GC_DELAY = 24h` before the
  GC worker may remove it (upstream `src/table/gc.rs`), and the worker sits Idle until the next
  entry is due — so `gc_todo` reads "the last day's deletes", not work waiting on resources. The
  48 h trace on 2026-09-10 lined up exactly: the 09-08 evening release's deletes drained 600k in
  the 09-10 00–01Z window, 24 h later; the #547 orphan reap added +770k in 4 h with the worker
  Idle and nothing wrong. The metric carries no entry age, so the belt waits out the delay plus a
  margin. A GC that IS stuck shows as the `object GC` worker's `Errors` column in
  `garage worker list` (287 on garage-2 from the 09-09 stall).
- **`GarageS3ServerErrors`** / **`GarageQuorumMembersRestarted`** — client-visible quorum loss:
  ≥3 × 500/503 in 5m, and two quorum members (re)started inside 5 min (the 2026-09-09 07:22Z
  rollout, which had no readiness probe yet, cycled all three in 31 s; both exprs replay true on
  it — the `/health` readiness probe + `minReadySeconds` 90 that now serialize a rollout landed
  afterwards, in #1555).
- **`GarageWriteProbeFailing`** / **`GarageWriteProbeSlow`** / **`GarageWriteProbeSilent`** —
  client-perspective write probe (homelab#1560) that exercises a signed PUT→GET→DELETE round-trip
  every minute against the in-cluster ClusterIP. The 2026-09-08 UploadPart p99 100 s had no
  Garage alert and no error returned to clients — server-side metrics alone are blind to this
  class. The three belts: any leg fails for 10m (sustained breakage), PUT p99 > 10s for 15m
  (performance regression that does not fully break), and no heartbeat for 10m+ (probe or Garage
  down). Source: CronJob in [`garage-write-probe/`](../argocd/resources/garage-write-probe/).
  ⚠ **Found 2026-09-10: every push from 09-08 to 09-10 was refused (HTTP 400 — the payload had
  no trailing newline) and Prometheus held no `garage_write_probe_*` series at all, so all three
  belts were inert and `Silent` could not fire on an absent series.** Fixed in #1588 (newline +
  `or absent(...)`); the lesson generalises: a pushgateway-fed belt needs BOTH a staleness clause
  (the gateway re-serves the last push forever) and an absence clause (a push that never landed
  is an empty vector, not a large one).
- **Node-level, not ours but load-bearing:** `NodeDiskIOSaturation` (kube-prometheus-stack;
  fired four short episodes on wk-metal-04 that week and resolved each time — the responder
  saw them, none became an issue), `LonghornVolumeDegraded/Faulted` (the volumes under the
  pods), `KubeNodeUnreachable`. `GarageMetaRotation*` (the loop's own belts) are in
  [`garage-meta-rotation/`](../argocd/resources/garage-meta-rotation/).
- **`GarageDisruptionBlocked`** / **`GarageDisruptionBudgetOpenAgainstSignal`**: the voluntary
  disruption gate's two failure directions. The first means closed for 2h, so no zone node can be
  drained. The second means open while the signal says no. See §Voluntary disruption below.

### Voluntary disruption — may a zone go now? (2026-09-22)

**The question lives with Garage, answered at the Kubernetes level** ([ADR-140](adr.md#adr-140--a-services-may-i-lose-a-member-now-lives-in-its-own-poddisruptionbudget-maintenance-verbs-stay-generic-2026-09-22)). Management scripts drain
nodes and nothing more: a drain respects PodDisruptionBudgets, and the `garage` PDB says whether a
Garage storage pod may be evicted right now. `node-maintenance.sh` knows no Garage (it refuses up
front on any multi-node budget at 0, and a drain that times out is its exit 2, retried by the
reconciler: [management-box.md](management-box.md) §MB4).

- **The signal:** the recording rule `garage:disruption_allowed` (1/0) in
  [`garage-alerts/prometheusrule.yaml`](../argocd/resources/garage-alerts/prometheusrule.yaml)
  group `garage-disruption`. It reads 1 only if all three clauses held at every minute of the last
  10: `min(cluster_healthy) == 1`, `max(block_resync_queue_length) <= 1000` over the peers, and
  every storage node scraped. A minute with no data counts as 0. The threshold, its 7-day
  statistics and the metrics considered and rejected are in the rule's header. Its home is there,
  not here.
- **Why the backlog clause.** `cluster_healthy` is connectivity: every partition's replicas are
  up. Garage (v2.3.0 when read) has no "caught up" notion (`/health` and `GetClusterHealth` are connectivity +
  quorum, src/api/admin/special.rs and api.rs). In the first box-run Talos rollout (2026-09-22),
  wk-metal-04 (garage-0's zone) went down at ~10:33Z on a 4.5–6.2k-block resync backlog left by
  wk-metal-01's reboot. Blocks written during the first absence then lived on one zone. The rule
  reads 0 throughout that window. PR #1880 briefly held the same gate inside the management
  script; this replaces it.
- **Why not readiness.** Readiness gates serving. After a zone rejoins, all three peers carry
  backlogs at once, so a backlog-based readiness would have emptied the S3 Service. Readiness stays
  `/health` (this node has quorum): [`argocd/platform/garage.yaml`](../argocd/platform/garage.yaml).
- **The budget:** [`garage-disruption/pdb.yaml`](../argocd/resources/garage-disruption/pdb.yaml)
  selects the three storage pods. `unhealthyPodEvictionPolicy: AlwaysAllow` means a not-Ready pod
  is already the missing zone and may always be evicted, which keeps "reboot the node with the
  wedged pod" open. Its `maxUnavailable` is runtime-owned. Git holds only the fail-closed 0 it is
  created with, and the ArgoCD app ignores the field (`RespectIgnoreDifferences`).
- **The controller:** a CronJob every minute
  ([`controller.py`](../argocd/resources/garage-disruption/controller.py), stdlib Python, the
  pinned `python:3.15-slim` image the other garage jobs use). It queries the signal and patches the
  PDB to `maxUnavailable: 1` on exactly one sample reading 1, and to `0` on anything else:
  0, absent, several series, or Prometheus unreachable. That is **fail closed**. RBAC is `get` +
  `patch` on that one PDB. It has no pod, secret or admin-API access.
- **Not gated by it:** the StatefulSet's own rolling update (readiness + `minReadySeconds`), the
  metadata rotation loop's pod delete (its own stricter gate, §Metadata reclamation), kubelet
  pressure eviction, and a plain `kubectl delete pod`.
- **Belts:** `GarageDisruptionBlocked` fires when the PDB has allowed 0 for 2h (the 7-day longest
  closed stretch was 82 min). `GarageDisruptionBudgetOpenAgainstSignal` fires when the PDB has been
  open for 5m while the signal is not 1. That happens when the CronJob stopped after opening it,
  or when the override is set. A dead CronJob also trips the generic `CronJobNotSucceeding`.

**Manual override: an emergency drain while Prometheus is down.** Fail closed means an unreadable
signal blocks every voluntary eviction of a Garage pod. Two ways past it, both deliberate:

1. **One drain:** `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data
   --disable-eviction` deletes pods instead of evicting them, which bypasses every PDB on that
   node, Garage's included. Check `garage status` yourself first. This is the upstream escape
   hatch and needs nothing from this gate.
2. **A sustained window** (several drains, the reconciler running): open the budget with an
   expiring annotation, which the controller honours until the time passes:
   `kubectl -n garage annotate pdb garage garage.teststuff.net/open-until=2026-09-22T18:00:00Z`
   (RFC3339 UTC). `GarageDisruptionBudgetOpenAgainstSignal` fires for as long as the annotation
   holds, which is intended. Remove it with `kubectl -n garage annotate pdb garage
   garage.teststuff.net/open-until-`, or let it expire. Suspending the CronJob does NOT work as an
   override: ArgoCD's selfHeal reverts `suspend` within minutes.

### Metadata reclamation — rotation, not compaction (ADR-114 addendum, 2026-09-06)

**There is no in-place compaction for LMDB, and there never will be.** The only reclamation
upstream offers is `mdb_env_copy2(…, MDB_CP_COMPACT)` — what `garage meta snapshot` calls — and
it writes a *new* file; it cannot shrink the live one. Every reclamation is therefore
copy-then-swap, and with one copy of the metadata that means stopping the store. This is why
`GarageDiskFillingUp` has been something to react to: at rf=1 there is no other move.

The file is a **high-water mark**: freed pages are reused but never returned, so any sustained
write churn ratchets it upward regardless of how little data is live. Measured 2026-09-06 —
live `data.mdb` **25.36 GB**, that day's compacted snapshot of the same data **3.95 GB**: 84% of
the volume was leaked pages, growing ~2.6 GB/day while the compacted size grew ~50 MB/day. It is
the FU-184 class recurring in its mild form: `MDB_CP_COMPACT` *succeeds* here (snapshots landed
06:11Z and 12:45Z), unlike 2026-08-24 where it refused outright, so the env is healthy and
nothing needs `lmdb-rebuild.py`.

**At rf ≥ 2 the problem dissolves rather than gets solved.** The target architecture above already
names the primitive for a corrupt node — `delete + garage repair tables`, resync from peers — and
a *deliberate* delete is the same operation:

> drop one zone's metadata → let it re-sync from the other two → next zone.

Quorum (2/3) serves reads and writes throughout, so there is no window. `garage repair tables`
("do a full sync of metadata tables") is a supported upstream operation, not a bespoke script —
**but a natively re-synced env is NOT compact.** Measured 2026-09-09, identical tables (1.93 M
objects) on all three nodes: garage-1, seeded from a finished compacted snapshot, holds **6.3 GB**;
garage-2, synced natively from garage-1, **16.2 GB**; garage-0, rotated natively from two peers
(step 8 of the build-out), **27.9 GB — `GarageDiskFillingUp` re-fired on it within a day of the
rotation**. A Merkle resync is random insertion into a fresh B-tree, the same ~20 KB/object shape
the 2026-08-24 restore measured, so a rotation that ends in `repair tables` ratchets the new env
straight back to the size it was meant to reclaim. **The loop's seed is therefore the snapshot,
not the resync**: copy a peer's latest *finished* snapshot into the new volume (38 s in the
[ledger](storage-ledger.md), delta sync after in seconds) and let `repair tables/blocks` only
verify. The native path stays the corrupt-node primitive, never the reclamation mechanism.

Three things the rotation loop needs before it is armed, none of which ADR-114 carried:

- **A measured full-table resync cost.** Measured in the build-out (ledger §The rf=3 build-out
  as run: ~27k items/min from healthy peers) — and found to be the wrong mechanism for
  reclamation (it re-bloats); the loop's seed is the snapshot, the resync only reconciles the
  ≤6 h delta.
- **A trigger, not a cron.** `GarageDiskFillingUp` already exists and already fires (per pod —
  the summary names the zone); rotating on the fill threshold makes the cadence follow whatever
  churn the workload happens to produce.
- **A health gate that refuses.** Never rotate while another zone is degraded or re-syncing;
  refuse if quorum would drop — the same discipline the layout ops already carry.

**The zone gate cleared 2026-09-07** — the third physical zone is `m70s`, and step 8 of §The
build-out was the first rotation run for real (measured in the ledger); the rf=1 interim swap is
history.

#### The loop as built (2026-09-09, `argocd/resources/garage-meta-rotation/`)

Two halves, both in git, nothing attended:

- **Seed** — `meta-rotate`, an init container in every garage pod (vendored-chart patch
  `extraInitContainers`, [`garage.yaml`](../argocd/platform/garage.yaml)). A no-op on every
  ordinary start. When the runtime ConfigMap `garage-meta-rotation-state` names THIS pod with a
  generation it has not applied, it replaces `/mnt/meta/db.lmdb` with the pod's **own latest
  finished** auto-snapshot (`/mnt/data/meta_snapshots/<ts>/db.lmdb` → `db.lmdb/data.mdb`) and
  Garage reconciles the ≤6 h delta from its two peers. "Finished" = written ≥10 min ago AND
  ≥90 % of the largest snapshot present (a pod deleted mid-snapshot leaves a truncated file of the
  same name shape). `node_key*` and the layout files stay, so the node id and the layout do
  not change — no `layout assign/remove` follows, unlike step 8. One greppable verdict line:
  `ROTATED` / `SKIP reason=…` / `ROTATE-FAIL`; the generation is recorded on the volume
  (`.meta-rotation-gen`) so a crash-loop never re-seeds.
- **Loop** — `controller.py`, a CronJob every 15 min. Trigger: **the alert** —
  `ALERTS{alertname="GarageDiskFillingUp",volume="metadata"}` firing, so cadence follows churn
  (addendum (b)); an idle run is one query and a heartbeat. Gate (addendum (c)): every garage pod
  Ready and ≥10 min old, every node `isUp` and not draining, no table with >10 000 Merkle/insert
  items queued on any node (write bursts reach ~3k; a resync is 28k–690k), every block resync queue <100 000 (churn peaks ~30k; a resync is 500k+), no rotation pending, none finished in the
  last 12 h. Then, for ONE zone: write the order → `delete pod` → wait Ready → read the init
  container's verdict → `LaunchRepairOperation tables` on that node (admin API, not exec) → wait
  until its `object`/`version`/`block_ref` item counts are within 0.5 % of the peers' and its
  queues are empty → record + push (`garage_meta_rotation_*` via the pushgateway). Belts:
  `GarageMetaRotationFailed`, `…ControllerSilent` (heartbeat >1 h), `…NotReclaiming`
  (`GarageDiskFillingUp` on metadata firing 6 h — the loop should have cleared it: gate refusing,
  seed skipping, or a compacted env that itself no longer fits = capacity, not leak).
- **Peer seed** (2026-12, the same init container's fresh-volume branch + the seat's
  [`scripts/garage-meta-seed.sh`](../scripts/garage-meta-seed.sh)) — the seed for a ZONE rotation
  (build-out step 8: new disk, new node id), where the pod has no live env and no snapshot of its
  own. Seat-ordered only; the controller never writes one, and a fresh volume without the order
  still starts empty (`SKIP reason=no-live-env`). The order is extra keys in the same ConfigMap:
  `SEED_SHA256`, `SEED_BYTES`, `SEED_SOURCE_IP`, `SEED_NOT_AFTER` (+ `SEED_FROM`/`SEED_SNAPSHOT`
  for the log, `SEED_PORT` 3990). The script's `order` starts a helper pod on the PEER's node with
  the peer's data volume mounted read-only (the 2026-09-07 same-node mount), runs
  `meta-rotate.sh pick` there — the same "finished" rule as above, then a sha256 — and writes the
  order with the helper's pod IP and a one-hour deadline (refusing while a controller rotation is
  pending — "By hand" below says what that does and does not cover). After the seat deletes the claims and the
  pod, the new pod's init container listens ONCE, accepting a connection from that IP only, for at
  most the time left to the deadline (≤30 min), receives into `db.lmdb.seeding/`, and installs it
  as `db.lmdb/` only if size and sha256 equal the order's: `SEEDED`, else `SEED-FAIL reason=…` and
  an empty start. `send` waits for the `SEED-LISTENING` line, streams from the helper (`nc`, helper
  → pod IP), reads the verdict, and removes the helper.
  - **Why this transport.** Nothing serves the database: the helper only connects out and lives
    ≤90 min (`activeDeadlineSeconds`), the receiver exists only while an unexpired order names its
    pod on a fresh volume, and the bytes are trusted because the hash came through the ConfigMap
    (writable by the seat and the controller's ServiceAccount), not through the stream — a forged
    DB would carry forged keys and grants into the cluster by CRDT merge, so the check is not
    optional. The namespace has no NetworkPolicy; the source-IP filter (busybox `nc -l -p PORT
    HOST`) and the hash stand in for one. No new credential, no standing part, no pod-template
    change (the script ConfigMap is mounted by name, the order arrives through the existing
    `envFrom`). Rejected: a read-only snapshot server sidecar or endpoint on every pod (standing,
    serves the whole DB to the cluster, rolls all three pods to add); the peer uploading its
    snapshot to an S3 bucket (Garage storing its own recovery seed during a degraded window, plus
    a write credential); `kubectl exec -i` streaming (broke at the API server on a 4 GB stdin,
    2026-09-07); keeping the hand `nc` + cordon dance (one more attended step per rotation).
  - **What is copied and what is not** (read in the v2.5.0 source, `src/rpc/system.rs`,
    `src/rpc/layout/manager.rs`, `src/block/manager.rs`, `src/model/snapshot.rs`): only
    `db.lmdb/data.mdb`. `node_key`/`node_key.pub`, `peer_list`, `cluster_layout`, `data_layout`
    (and `scrub_info`, `resync_cfg`, `lifecycle_worker_state`) are separate files beside the DB, so
    the node generates its own id on first start, exactly as on an empty volume. Inside the DB
    nothing is keyed by the holder's node id in a way the new id breaks: tables, Merkle trees and
    `block_local_rc` are content-derived; the local index counters (`local_counter_v2:*`) are the
    sums of the copied table rows and are published under the NEW id from then on (the global
    counter takes the max over the layout's nodes, so the dead id's column drops out with
    `layout remove`); the peer's `gc_todo_v2` and block resync queues are re-checked work, safe to
    redo (GC confirms with every storage node before deleting). Upstream documents only the
    same-node restore (operations/recovering, "restore from a snapshot … then `repair -a tables`");
    the cross-node use rests on that reading and on the 2026-09-07 seed of garage-1.
  - **The one ordering hazard:** a node whose tables are full but which sits in no storage set
    offloads them (`src/table/sync.rs` `offload_partition`: push to the storage nodes, then delete
    locally). Until `layout apply` names the new id, the layout's third member is the dead old id,
    and offload needs every storage node to answer, so it cannot complete — which is why step 8
    assigns the new id and removes the old in ONE version.
  - **Unproven until the first real rotation:** the transfer rate over the pod network into a
    Longhorn v1 volume (the 2026-09-07 38 s for 4.1 GB was pod-to-pod onto the old classes), and
    the delta reconcile from a seed hours old rather than ~1.5 h.

**By hand** (the loop refusing is the normal reason): set the order and delete the pod —
`kubectl -n garage create cm garage-meta-rotation-state --from-literal=ROTATE_TARGET=garage-N
--from-literal=ROTATE_GENERATION=<last+1> -o yaml --dry-run=client | kubectl apply -f -`, then
`kubectl -n garage delete pod garage-N`, read `kubectl logs garage-N -c meta-rotate`, then
`garage repair --yes tables` on that pod and watch `garage stats -a` converge. The controller's
next run sees `STATE` unset and treats the ConfigMap as history. A step-8 zone rotation (fresh
volumes, new node id) takes the **peer seed** above. What protects the seed order from the
controller, exactly: `order` **refuses while a controller rotation is pending** (`STATE=pending` —
that CronJob run holds the state in memory until its terminal `finish()`, a full PUT that would
erase every `SEED_*` key), checked before the helper starts and again just before the write; the
order it writes carries `FINISHED_AT` = now, so the controller's **next** runs refuse for their
12 h cooldown and none writes over it. Not covered: a controller run already past its gate in the
seconds before it writes `pending` — then the seed fails closed (empty start, `send` reports no
`SEED-LISTENING`) and the native path runs. Without an
order it still coexists with the loop: the fresh meta volume has no live env, so the init
container logs `SKIP reason=no-live-env` and records the generation, and the controller's gate
refuses for the resync's whole duration (queues) — verified on the 2026-09-09 20:05Z rotation of
garage-0 onto the 7600p (ledger §The rf=3 build-out as run). **Never** use `repair tables`
alone as the reclamation: measured 2026-09-09, a natively re-synced env is 3–4× the compacted
size (§above), which is the fill this loop exists to clear.

## Upgrading

Upstream splits upgrades in two (`doc/book/operations/upgrading.md`). Inside one major
(v2.3 → v2.5) protocols and data structures stay compatible, so a running cluster may mix v2.x
versions: check health, run `garage repair --all-nodes --yes tables`, then replace nodes one at a
time, no downtime. Compatibility is not reversibility: a minor can be one-way — v2.5.0's release
notes say once a node is upgraded it must not be downgraded, so `git revert` is not a rollback
there (a forward fix, or the `preflight` snapshot, a human decides; read each release's notes for
that line). A major
(v2 → v3) changes the RPC protocol or the metadata format and has its own migration guide.

- **A patch** merges on the bot's review; ArgoCD's sync rolls the StatefulSet.
- **A minor** is merged by a person for now, inside a declared maintenance window:
  1. `devbox run -- bash scripts/garage-upgrade.sh preflight --kubeconfig tofu/kubeconfig` —
     refuses unless `garage:disruption_allowed` is 1, the StatefulSet is settled, every node
     reports one version and the write probe is green; then takes a metadata snapshot on each node
     in turn (the restore point for a one-way release, and across a major; writes made since the
     snapshot are lost) and launches the table repair. The signal closes for ~10 minutes after any
     resync spike — wait, do not override. A snapshot took 5.5 minutes on wk-metal-01.
  2. Merge the Renovate PR. The sync rolls one zone at a time behind readiness and
     `minReadySeconds`. The roll does not wait for the resync backlog (§Voluntary disruption, "Not
     gated by it").
  3. `… garage-upgrade.sh verify --to <version> --kubeconfig tofu/kubeconfig` — retries until
     every node runs the target version, every partition has all replicas up and the write probe
     is green.

  First run: homelab#3344, v2.3.0 → v2.5.0, 2026-11-13 (three zones in 11 minutes, no alert). The
  two verbs are meant to become the Garage Application's PreSync / PostSync hooks, stopping and
  paging on a refusal. No automatic revert is planned: a release can be one-way, and a one-way
  release stops and escalates to a person (operator, 2026-11-13).
- **A major** is a person's decision (operator, 2026-11-13): read upstream's migration guide for
  that version first.

## Static-website serving (3902, live 2026-07-14)

`s3.web.rootDomain = ".teststuff.net"` (`argocd/platform/garage.yaml`): any **website-enabled** bucket is served
anonymously at `https://<global_alias>.teststuff.net` (HAProxy VIP → 40.16:3902 → Garage web;
the S3 API keeps 403ing anonymous reads — this is the one browser-consumable seam). Because the
**bucket alias IS the hostname**, website bucket aliases MUST be stack-namespaced
(`oracle-specs`, not `specs` — a generic alias squats the name for every future stack; bit live
on the first consumer, oracle-iac#7). Non-website buckets stay dark regardless of alias. Each
new site name still needs the OPNsense cert/HAProxy/Unbound entries (runbook §HTTPS name —
mind the sign-before-haproxy order).
