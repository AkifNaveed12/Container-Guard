# 07 — Configuration Policy Rules (CFG-001 … CFG-012)

## 1. Engine contract
```python
class RuleResult(BaseModel):
    rule_id: str
    passed: bool
    severity: Literal["info","low","medium","high","critical"]
    observed: dict
    expected: dict
    recommendation: str
    advisory: bool = False      # true when a policy.yaml exception applies

Rule = Callable[[NormalizedContainer, PolicyContext], RuleResult]
```
- Rules are **pure functions**: no I/O, no model input, deterministic. Each lives in `rules/cfg_0xx.py` with a docstring that cites its source (CIS Docker Benchmark section / OWASP cheat sheet).
- Fields are read from the *normalized* snapshot. The table below lists the original `docker inspect` path for traceability.
- **Severity context modifiers** are deterministic:
  - `+1` level if the container is running **and** publishes a port on `0.0.0.0`/`::`.
  - `-1` level (minimum `info`) if the container is labelled `containerguard.disposable=true`.
  - The modifier is recorded in `observed.severity_modifiers`.

## 2. Rules
| Rule | Control | `docker inspect` path(s) | Fails when | Base severity | ATT&CK hint |
|---|---|---|---|---|---|
| CFG-001 | Privileged container | `HostConfig.Privileged` | `== true` | critical | T1611 Escape to Host |
| CFG-002 | Docker socket mounted | `Mounts[].Source`, `HostConfig.Binds` | Source matches `/var/run/docker.sock`, `/run/docker.sock`, or `*/docker.sock` | critical | T1611, T1610 Deploy Container |
| CFG-003 | Sensitive writable host mount | `Mounts[]` (`Type=bind`, `RW`) | RW bind with source in `{/, /etc, /root, /boot, /proc, /sys, /var/lib/docker, /usr, /lib, /bin, /sbin, /home}` or a subpath | high (critical for `/`) | T1611 |
| CFG-004 | Host PID namespace | `HostConfig.PidMode` | `== "host"` | high | T1611, T1057 Process Discovery |
| CFG-005 | Unexpected host networking | `HostConfig.NetworkMode` | `== "host"` and the workload is not in `policy.yaml: expect.host_network` | high | T1611 |
| CFG-006 | Excessive capabilities | `HostConfig.CapAdd`, `HostConfig.CapDrop` | CapAdd ∩ {`ALL`, `SYS_ADMIN`, `SYS_PTRACE`, `SYS_MODULE`, `DAC_READ_SEARCH`, `NET_ADMIN`, `SYS_RAWIO`, `BPF`, `PERFMON`} ≠ ∅ | high (critical for `ALL` / `SYS_ADMIN`) | T1611, T1068 |
| CFG-007 | Runs as root | `Config.User` (+ userns) | User is `""`, `"0"`, `"root"`, or `"0:*"`, **and** user-namespace remapping is not active | medium | — |
| CFG-008 | no-new-privileges not set | `HostConfig.SecurityOpt` | No `no-new-privileges` / `no-new-privileges:true` | low | T1548 Abuse Elevation Control |
| CFG-009 | Resource / PID limits absent | `HostConfig.Memory`, `HostConfig.NanoCpus`/`CpuQuota`, `HostConfig.PidsLimit` | Memory == 0 **or** PidsLimit ∈ {null, 0, -1} | medium | T1499 Endpoint DoS |
| CFG-010 | Writable root FS where not needed | `HostConfig.ReadonlyRootfs` | `false` and the workload is in `policy.yaml: expect.readonly_rootfs` (otherwise advisory `info`) | low / info | — |
| CFG-011 | Unexpected public port exposure | `NetworkSettings.Ports`, `HostConfig.PortBindings` | A binding with HostIp ∈ {`""`, `0.0.0.0`, `::`} on a port **not** in `policy.yaml: expect.public_ports[workload]` | medium (high for 22, 2375, 2376, 5432, 6379, 27017, 9200) | T1133 External Remote Services |
| CFG-012 | Seccomp disabled | `HostConfig.SecurityOpt` | Contains `seccomp=unconfined` or `seccomp:unconfined` (`Privileged` also implies it, but that is reported by CFG-001 only) | high | T1611 |

> Note on CFG-007 / CFG-010: the proposal correctly says these are **not evidence of compromise**. They never open an incident on their own (incident threshold = high).

## 3. `policies/policy.yaml` (shape)
```yaml
version: 1
defaults:
  incident_min_severity: high
  sensitive_paths: [/, /etc, /root, /boot, /proc, /sys, /var/lib/docker, /usr, /lib, /bin, /sbin, /home]
  dangerous_caps: [ALL, SYS_ADMIN, SYS_PTRACE, SYS_MODULE, DAC_READ_SEARCH, NET_ADMIN, SYS_RAWIO, BPF, PERFMON]
  high_risk_ports: [22, 2375, 2376, 5432, 6379, 27017, 9200]
expect:
  host_network: []                          # workloads allowed host networking
  readonly_rootfs: ["compose:demo/api"]     # workloads that should be RO
  public_ports:
    "compose:demo/web": [80, 443]
exceptions:
  - workload: "compose:monitoring/cadvisor"
    rules: [CFG-003, CFG-004]
    reason: "cAdvisor requires host /sys and pid namespace"
    expires: 2027-03-01
```
Exceptions turn a failing result into `advisory`. Expired exceptions are ignored and generate a warning.

## 4. Fixture matrix (tests/fixtures/containers/)
Each rule has at least **one insecure and one secure** compose fixture, plus edge cases:

| Rule | Insecure fixture | Secure fixture | Edge cases |
|---|---|---|---|
| CFG-001 | `privileged: true` | default | privileged + disposable label (severity −1) |
| CFG-002 | `-v /var/run/docker.sock:/var/run/docker.sock` | no mount | `:ro` mount still fails (RO socket ≠ RO API) |
| CFG-003 | `-v /etc:/host-etc` | `-v /etc/hostname:/x:ro` | `/etc` RO → pass; `/home/user/app` RW → fail (subpath of /home) |
| CFG-004 | `pid: host` | default | `pid: container:x` → pass |
| CFG-005 | `network_mode: host` | bridge | host + exception → advisory |
| CFG-006 | `cap_add: [SYS_ADMIN]` | `cap_drop: [ALL]` | `cap_add: [NET_BIND_SERVICE]` → pass |
| CFG-007 | default image (root) | `user: "1000:1000"` | `user: "0:1000"` → fail |
| CFG-008 | default | `security_opt: [no-new-privileges:true]` | `no-new-privileges` bare → pass |
| CFG-009 | no limits | `mem_limit` + `pids_limit` | pids_limit only → fail (no memory) |
| CFG-010 | RW, workload in expect list | `read_only: true` | RW, not in list → info advisory |
| CFG-011 | `ports: ["6379:6379"]` | `ports: ["127.0.0.1:8080:80"]` | expected 80 public → pass |
| CFG-012 | `security_opt: [seccomp=unconfined]` | default | custom profile path → pass |

These fixtures form the labelled dataset for the precision/recall metric (doc 10). Rule unit tests run on **recorded inspect JSON** (no Docker needed in CI). An integration job on the VM starts the real fixtures.
