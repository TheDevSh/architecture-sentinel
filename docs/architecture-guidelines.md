# Cloud architecture guidelines

A single set of architecture guidelines drawn from the AWS, Azure, and Google Cloud well-architected frameworks. Use it when designing a system or reviewing one.

- **Basis:** the public framework pages, read on 30 December 2026. The wording here is a summary, not the providers' text. Follow the links for the full guidance.
- **Scope:** mostly guidance you can judge from a diagram and a short description. Team processes are covered only briefly.
- **Status:** this is not an official document of any provider. A dash means no matching guidance was found on the pages read, not that the provider has none.
- **Check column:** the ID of the matching Arch Sentinel check in [`app/standards/`](../app/standards/).

## Contents

1. [How the frameworks line up](#how-the-frameworks-line-up)
2. [Ten guidelines to start with](#ten-guidelines-to-start-with)
3. [Reliability: staying available](#reliability-staying-available)
4. [Reliability: coping with failure](#reliability-coping-with-failure)
5. [Security](#security)
6. [Cost](#cost)
7. [Performance and structure](#performance-and-structure)
8. [Operations](#operations)
9. [AI and agentic systems](#ai-and-agentic-systems)
10. [Sustainability](#sustainability)
11. [Where the providers differ](#where-the-providers-differ)
12. [Checks with no provider source](#checks-with-no-provider-source)
13. [Gaps in this document](#gaps-in-this-document)

## How the frameworks line up

| Topic | AWS | Azure | Google Cloud |
|---|---|---|---|
| Reliability | [Reliability](https://docs.aws.amazon.com/wellarchitected/latest/framework/reliability.html) | [Reliability](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) | [Reliability](https://docs.cloud.google.com/architecture/framework/reliability) |
| Security | [Security](https://docs.aws.amazon.com/wellarchitected/latest/framework/security.html) | [Security](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | [Security, privacy, and compliance](https://docs.cloud.google.com/architecture/framework/security) |
| Cost | [Cost optimization](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost-optimization.html) | [Cost Optimization](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/checklist) | [Cost optimization](https://docs.cloud.google.com/architecture/framework/cost-optimization) |
| Performance | [Performance efficiency](https://docs.aws.amazon.com/wellarchitected/latest/framework/performance-efficiency.html) | [Performance Efficiency](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/checklist) | [Performance optimization](https://docs.cloud.google.com/architecture/framework/performance-optimization) |
| Operations | [Operational excellence](https://docs.aws.amazon.com/wellarchitected/latest/framework/operational-excellence.html) | [Operational Excellence](https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/checklist) | [Operational excellence](https://docs.cloud.google.com/architecture/framework/operational-excellence) |
| Sustainability | [Sustainability](https://docs.aws.amazon.com/wellarchitected/latest/framework/sustainability.html) | No separate pillar | [Sustainability](https://docs.cloud.google.com/architecture/framework/sustainability) |
| AI and agents | [Agentic AI Lens](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentic-ai-lens.html) | Not found on the pages read | [AI and ML](https://docs.cloud.google.com/architecture/framework/perspectives/ai-ml) and [Agentic AI](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai) perspectives |

## Ten guidelines to start with

All three frameworks support these.

1. **Remove single points of failure.** Run critical components in more than one failure domain.
2. **Decouple with queues or events.** Do not make users wait for work that can finish later.
3. **Expect dependencies to fail.** Isolate failures and keep the core flow running without optional parts.
4. **Keep instances stateless.** Store session and run state outside them.
5. **Match recovery to importance.** Set recovery targets first, then choose the design that meets them.
6. **Verify every caller.** Do not trust a request because of the network it came from.
7. **Grant the least access that works,** to people, services, and agents.
8. **Segment the network** so one breach does not reach everything.
9. **Encrypt data** in transit and at rest.
10. **Let capacity follow demand** instead of running for the peak.

## Reliability: staying available

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Run redundant instances** | Critical components have several instances that do not share a zone, rack, or power source. | [REL10-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel10.html) | [RE:05](https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy) | [Build highly available systems through resource redundancy](https://docs.cloud.google.com/architecture/framework/reliability/build-highly-available-systems) | AVL-01, DES-08 |
| **Route around failures** | Health-checked load balancing sends traffic only to healthy instances. | [REL11-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel11.html), [PERF04-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf04.html) | [RE:05](https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy) | [Build highly available systems through resource redundancy](https://docs.cloud.google.com/architecture/framework/reliability/build-highly-available-systems) | AVL-02 |
| **Automate failover** | A standby exists and is promoted without a long manual procedure. | [REL11-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel11.html), [REL11-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel11.html) | [RE:07](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | [Build highly available systems through resource redundancy](https://docs.cloud.google.com/architecture/framework/reliability/build-highly-available-systems) | AVL-03 |
| **Back up data separately** | Backups are automatic, encrypted, and isolated from production. Replication does not replace them. | [REL09-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel09.html), [REL09-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel09.html), [REL09-BP05](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel09.html) | – | [Perform testing for recovery from data loss](https://docs.cloud.google.com/architecture/framework/reliability/perform-testing-for-recovery-from-data-loss) | AVL-04 |
| **Test restores** | Data is restored on a schedule to prove the backups work. | [REL09-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel09.html) | – | [Perform testing for recovery from data loss](https://docs.cloud.google.com/architecture/framework/reliability/perform-testing-for-recovery-from-data-loss) | AVL-04 |
| **Set recovery targets** | Allowed downtime and data loss are defined by business impact. | [REL13-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13.html) | [RE:04](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) | [Perform testing for recovery from data loss](https://docs.cloud.google.com/architecture/framework/reliability/perform-testing-for-recovery-from-data-loss) | AVL-05 |
| **Plan for losing a site or region** | The recovery strategy meets those targets and is tested. | [REL13-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13.html), [REL13-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13.html) | [RE:09](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery) | – | AVL-05 |
| **Keep spare capacity** | The remaining zones or sites can carry the load when one is lost. | [REL11-BP05](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel11.html) | [RE:05](https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy) | – | AVL-07 |
| **Know your critical flows** | Flows are ranked by importance, and their possible failures are worked through. | – | [RE:02](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist), [RE:03](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) | – | AVL-06 |

## Reliability: coping with failure

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Loosen dependencies** | Components talk through queues, events, or clear interfaces. | [REL04-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel04.html) | [RE:07](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | [Promote modular design](https://docs.cloud.google.com/architecture/framework/performance-optimization/promote-modular-design) | RES-02, DES-06 |
| **Set timeouts and limit retries** | Every remote call has a timeout. Retries are bounded and back off. | [REL05-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel05.html), [REL05-BP05](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel05.html) | [RE:07](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | – | RES-01 |
| **Make repeats safe** | Processing the same request twice has no extra effect. | [REL04-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel04.html) | – | – | RES-03 |
| **Protect against overload** | Excess traffic is throttled, queued with a limit, or dropped early. | [REL05-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel05.html), [REL05-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel05.html) | – | [Design for graceful degradation](https://docs.cloud.google.com/architecture/framework/reliability/graceful-degradation) | RES-04 |
| **Degrade gracefully** | The core flow still works, perhaps reduced, when a dependency is down. | [REL05-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel05.html) | [RE:07](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | [Design for graceful degradation](https://docs.cloud.google.com/architecture/framework/reliability/graceful-degradation) | RES-05 |
| **Contain failures** | Bulkheads, cells, or deployment stamps limit how far a fault spreads. | [REL10-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel10.html) | [RE:07](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | – | RES-07 |
| **Keep failed messages** | Messages that cannot be processed go to a dead-letter queue. | – | [RE:07](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | – | RES-08 |
| **Detect failures early** | Every layer is monitored, not only the front end. | [REL11-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel11.html) | [RE:10](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) | [Build highly available systems through resource redundancy](https://docs.cloud.google.com/architecture/framework/reliability/build-highly-available-systems) | RES-06 |
| **Test failure** | Faults are injected and recovery is measured against the targets. | [REL13-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13.html) | [RE:08](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) | – | – |

## Security

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Authenticate everyone and everything** | People and services use a central identity provider. Each request is verified. | [SEC02-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec02.html) | [SE:05](https://learn.microsoft.com/en-us/azure/well-architected/security/identity-access) | [Implement zero trust](https://docs.cloud.google.com/architecture/framework/security/implement-zero-trust) | SEC-01 |
| **Grant least privilege** | Each component has its own narrow identity. | [SEC03-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec03.html) | [SE:05](https://learn.microsoft.com/en-us/azure/well-architected/security/identity-access) | [Implement zero trust](https://docs.cloud.google.com/architecture/framework/security/implement-zero-trust) | SEC-02 |
| **Limit network exposure** | Only intended entry points are public. Stores and admin tools are private. | [SEC05-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec05.html) | [SE:06](https://learn.microsoft.com/en-us/azure/well-architected/security/networking) | [Implement zero trust](https://docs.cloud.google.com/architecture/framework/security/implement-zero-trust) | SEC-03 |
| **Segment the network** | Layers and perimeters stop an attacker from moving sideways. | [SEC05-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec05.html) | [SE:04](https://learn.microsoft.com/en-us/azure/well-architected/security/segmentation) | [Implement security by design](https://docs.cloud.google.com/architecture/framework/security/implement-security-by-design) | SEC-04 |
| **Encrypt in transit** | Traffic that crosses a boundary is encrypted, and both ends are authenticated. | [SEC09-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec09.html), [SEC09-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec09.html) | [SE:07](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | [Implement security by design](https://docs.cloud.google.com/architecture/framework/security/implement-security-by-design) | SEC-05 |
| **Encrypt at rest** | Stores and backups are encrypted, with keys managed through their lifecycle. | [SEC08-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec08.html), [SEC08-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec08.html), [REL09-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel09.html) | [SE:07](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | [Implement security by design](https://docs.cloud.google.com/architecture/framework/security/implement-security-by-design) | SEC-06 |
| **Protect secrets** | Credentials are short-lived where possible and kept in a secret store. | [SEC02-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec02.html), [SEC02-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec02.html) | [SE:09](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | – | SEC-07 |
| **Match protection to sensitivity** | Data is classified, and controls follow the classification. | [SEC07-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec07.html), [SEC07-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec07.html) | [SE:03](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | – | SEC-08 |
| **Inspect traffic at the edge** | A firewall or web application firewall filters public traffic. | [SEC05-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/sec05.html) | [SE:06](https://learn.microsoft.com/en-us/azure/well-architected/security/networking) | [Implement zero trust](https://docs.cloud.google.com/architecture/framework/security/implement-zero-trust) | SEC-09 |
| **Monitor for threats** | Security events are logged and raise alerts. | – | [SE:10](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | [Implement zero trust](https://docs.cloud.google.com/architecture/framework/security/implement-zero-trust) | SEC-09 |
| **Reduce the attack surface** | Unneeded services, ports, and access are removed. | – | [SE:08](https://learn.microsoft.com/en-us/azure/well-architected/security/checklist) | [Implement security by design](https://docs.cloud.google.com/architecture/framework/security/implement-security-by-design) | – |

## Cost

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Scale with demand** | Capacity rises and falls with load, and stops when work is done. | [COST08-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost08.html), [COST06-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost06.html) | [CO:12](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/optimize-scaling-costs) | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage), [Take advantage of elasticity](https://docs.cloud.google.com/architecture/framework/performance-optimization/elasticity) | COST-01 |
| **Avoid repeated work** | Caches and content delivery networks serve repeated reads. | [PERF03-BP05](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf03.html) | [CO:12](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/optimize-scaling-costs) | – | COST-02 |
| **Smooth peaks** | A queue or throttle absorbs bursts, so capacity is not sized for them. | [COST08-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost08.html) | [CO:12](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/optimize-scaling-costs) | – | COST-06 |
| **Right-size components** | Resource types and sizes match the workload. Unused ones are removed. | [PERF02-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf02.html), [COST03-BP02](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost03.html) | [CO:07](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/checklist) | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage) | COST-07 |
| **Share where it is safe** | Common functions and non-production environments share resources. | [COST06-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost06.html) | [CO:14](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/checklist) | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage) | COST-03 |
| **Reduce data transfer** | Large flows stay inside a zone or region where possible. | [COST04-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost04.html) | – | – | COST-04 |
| **Manage data over time** | Old data moves to cheaper storage or is deleted. | [COST03-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost03.html) | [CO:10](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/checklist) | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage) | COST-05 |
| **Spend by priority** | The most important flows get the most spending. | [COST05-BP05](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost05.html) | [CO:09](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/checklist) | [Cost optimization pillar](https://docs.cloud.google.com/architecture/framework/cost-optimization) | – |
| **Choose the right pricing** | Commitments and discounted capacity fit steady or interruptible work. | – | [CO:05](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/checklist) | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage) | – |

## Performance and structure

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Scale out** | Load is met by adding instances, not only bigger ones. | [PERF02-BP04](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf02.html) | [PE:05](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/scale-partition) | [Take advantage of horizontal scalability](https://docs.cloud.google.com/architecture/framework/reliability/horizontal-scalability), [Take advantage of elasticity](https://docs.cloud.google.com/architecture/framework/performance-optimization/elasticity) | DES-07 |
| **Stay stateless** | Any instance can serve any request. | [REL05-BP06](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel05.html) | [PE:05](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/scale-partition) | [Take advantage of horizontal scalability](https://docs.cloud.google.com/architecture/framework/reliability/horizontal-scalability), [Promote modular design](https://docs.cloud.google.com/architecture/framework/performance-optimization/promote-modular-design) | DES-09 |
| **Build in modules** | Components have clear interfaces and scale separately. | – | [PE:05](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/scale-partition) | [Promote modular design](https://docs.cloud.google.com/architecture/framework/performance-optimization/promote-modular-design) | DES-01 |
| **Keep it simple** | The design is no more complex than its goals need. | – | [RE:01](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) | – | DES-01 |
| **Choose fitting compute** | The compute model suits each component. | [PERF02-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf02.html) | [PE:03](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/checklist) | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage) | COST-20 |
| **Choose fitting data stores** | Each dataset uses a store that suits its access pattern. | [PERF03-BP01](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf03.html) | [PE:08](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/checklist) | – | DES-10 |
| **Cache hot reads** | Read-heavy paths do not all reach the database. | [PERF03-BP05](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf03.html) | [CO:12](https://learn.microsoft.com/en-us/azure/well-architected/cost-optimization/optimize-scaling-costs) | – | DES-07 |
| **Place resources near users and data** | Location and connection type suit the traffic. | [PERF04-BP03](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf04.html), [PERF04-BP06](https://docs.aws.amazon.com/wellarchitected/latest/framework/perf04.html) | – | [Optimize resource usage](https://docs.cloud.google.com/architecture/framework/cost-optimization/optimize-resource-usage) | – |
| **Plan capacity** | Known peaks are prepared for ahead of time. | – | [PE:02](https://learn.microsoft.com/en-us/azure/well-architected/performance-efficiency/checklist) | [Take advantage of elasticity](https://docs.cloud.google.com/architecture/framework/performance-optimization/elasticity) | – |

## Operations

These matter, but a diagram rarely shows them. Ask about them in a review.

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Observe the whole system** | Metrics, logs, and traces cover every component. | [Operational excellence pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/operational-excellence.html) | [OE:07](https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/checklist) | [Operational excellence pillar](https://docs.cloud.google.com/architecture/framework/operational-excellence) | RES-06 |
| **Automate delivery** | Changes go through predictable, automated pipelines. | [Operational excellence pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/operational-excellence.html) | [OE:06](https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/checklist) | [Operational excellence pillar](https://docs.cloud.google.com/architecture/framework/operational-excellence) | – |
| **Release safely** | Changes are small, gated, and rolled out gradually. | [Operational excellence pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/operational-excellence.html) | [OE:11](https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/checklist) | [Operational excellence pillar](https://docs.cloud.google.com/architecture/framework/operational-excellence) | – |
| **Prepare for incidents** | The response is planned, and lessons lead to fixes. | [Operational excellence pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/operational-excellence.html) | – | [Operational excellence pillar](https://docs.cloud.google.com/architecture/framework/operational-excellence) | – |

## AI and agentic systems

| Guideline | What good looks like | AWS | Azure | Google Cloud | Check |
|---|---|---|---|---|---|
| **Defend against prompt injection** | Untrusted text is filtered at several layers before it can influence a model that acts. | [AGENTSEC08-BP01](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec08.html) | – | [Use AI securely and responsibly](https://docs.cloud.google.com/architecture/framework/security/use-ai-securely-and-responsibly) | SEC-22 |
| **Filter model output** | Output is checked for sensitive data before it is shown, stored, or run. | [AGENTSEC08-BP02](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec08.html) | – | – | SEC-24 |
| **Give agents their own identity** | Agent and human permissions are separate, and limited per task. | [AGENTSEC03-BP02](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec03.html), [AGENTSEC03-BP03](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec03.html) | – | – | SEC-23 |
| **Require approval for risky actions** | A person approves high-risk or irreversible actions. | [AGENTSEC04-BP02](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04.html), [AGENTREL02-BP05](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentrel02.html) | – | [Agentic AI perspective: Reliability](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/reliability) | SEC-25, DES-31 |
| **Sandbox tools** | Tools run in short-lived, isolated environments with resource limits. | – | – | [Agentic AI perspective: Cost optimization](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/cost-optimization) | SEC-23, DES-32 |
| **Limit loops and spending** | Sessions and tools have quotas or token budgets. | – | – | [Agentic AI perspective: Cost optimization](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/cost-optimization), [Agentic AI perspective: Reliability](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/reliability) | COST-24, RES-24 |
| **Put fixed logic around the model** | A controller and schema checks limit what the model can cause. | – | – | [Agentic AI perspective: Reliability](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/reliability) | DES-31 |
| **Save state outside the agent** | Checkpoints let a stopped run resume. | – | – | [Agentic AI perspective: Reliability](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/reliability) | AVL-22 |
| **Have a fallback** | Another model, a cache, or a simpler path takes over when a model or tool fails. | [AGENTREL04-BP03](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentrel04.html) | – | [AI and ML perspective: Reliability](https://docs.cloud.google.com/architecture/framework/perspectives/ai-ml/reliability), [Agentic AI perspective: Reliability](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/reliability) | AVL-21, RES-23 |
| **Make agent actions safe to repeat** | A retried action does not take effect twice. | [AGENTREL06-BP04](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentrel06.html) | – | – | RES-24 |
| **Match the model to the task** | Simple steps use smaller models. Repeated requests are cached. | [AGENTCOST02-BP01](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentcost02.html), [AGENTCOST02-BP03](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentcost02.html) | – | [Agentic AI perspective: Cost optimization](https://docs.cloud.google.com/architecture/framework/perspectives/agentic-ai/cost-optimization) | COST-23 |
| **Trace agent runs** | Traces cover each agent and tool call. | [AGENTOPS05-BP01](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentops05.html) | – | – | DES-32 |
| **Secure ML pipelines** | Training data and models are access-controlled and isolated. | – | – | [AI and ML perspective: Security](https://docs.cloud.google.com/architecture/framework/perspectives/ai-ml/security) | SEC-21 |
| **Release models gradually** | Traffic is split between model versions, so a bad one can be withdrawn. | – | – | [AI and ML perspective: Performance optimization](https://docs.cloud.google.com/architecture/framework/perspectives/ai-ml/performance-optimization) | DES-29 |

## Sustainability

AWS and Google Cloud have a sustainability pillar. The points they share mostly match the cost guidelines above.

- **Use only what you need:** right-size resources and remove idle ones.
- **Manage data over time:** keep less, and archive what is rarely used.
- **Measure and improve:** track environmental impact over time.
- **Choose low-carbon regions:** listed by Google Cloud.

Sources: [AWS](https://docs.aws.amazon.com/wellarchitected/latest/framework/sustainability.html), [Google Cloud](https://docs.cloud.google.com/architecture/framework/sustainability).

## Where the providers differ

The frameworks agree on most points. These differences are in emphasis.

| | AWS | Azure | Google Cloud |
|---|---|---|---|
| **Form** | Questions with numbered best practices | Checklists with numbered items | Named principles with recommendations |
| **Stands out for** | The most detailed failure guidance, such as [static stability and avoiding the control plane during recovery](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel11.html) | [Rating flows by importance](https://learn.microsoft.com/en-us/azure/well-architected/reliability/checklist) and [deployment stamps](https://learn.microsoft.com/en-us/azure/well-architected/reliability/self-preservation) | [Zero trust](https://docs.cloud.google.com/architecture/framework/security/implement-zero-trust) as a principle, and a preference for managed services |
| **Agent guidance** | A full lens covering all pillars | Not found on the pages read | Reliability and cost pages, with detail on state, sandboxes, and fallbacks |

For a multi-cloud or on-premise system, use the guideline itself and ignore the product names on the linked pages.

## Checks with no provider source

Arch Sentinel also checks these. They are common engineering practice, but no matching page was found among those read.

- **Data ownership** (DES-02)
- **Complete flows** (DES-03)
- **No circular dependencies** (DES-05)
- **Serverless limits** (DES-22, Serverless)
- **Client and server split** (DES-23, Web frontend plus backend)
- **Mobile conditions** (DES-24, Mobile)
- **Data platform flow** (DES-26, Data engineering platform)
- **Analytics separation** (DES-27, Analytics or BI)
- **Repeatable analysis** (DES-28, Data science project)
- **Edge conditions** (DES-34, IoT or edge)
- **Untrusted clients** (SEC-20, Web or mobile)
- **Missed runs** (AVL-20, Data or batch pipeline)
- **Lost connections** (RES-20, Mobile or edge)

## Gaps in this document

- **Azure AI guidance:** the [workloads page](https://learn.microsoft.com/en-us/azure/well-architected/workloads) did not link to it in the text that was read.
- **AWS best practices:** taken from the question pages. The page for each individual practice was not read.
- **Google AI and agentic pages:** some were long and partly read as summaries.
- **Specialist guides:** AWS lenses for telecoms, media, financial services, and others were not read.
- **Changes over time:** the frameworks are updated often. Check the linked page before relying on a detail.
