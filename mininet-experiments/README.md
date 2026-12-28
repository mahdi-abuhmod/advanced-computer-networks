# Mininet Network Experiments

This assignment explores network topologies, congestion and link failure recovery using Mininet in a Linux virtual machine.

## Tasks

| Task | Description | Source |
| --- | --- | --- |
| 1 | Basic and custom topologies | [custom_topology.py](custom_topology.py) |
| 2 | TCP and UDP traffic sharing a bottleneck; compare FIFO, SFQ and FQ-CoDel | [congestion_topology.py](congestion_topology.py) |
| 3 | Two redundant paths with a Ryu controller using OpenFlow 1.3 | [task3_topology.py](task3_topology.py), [task3_controller.py](task3_controller.py) |

## Running the topologies

The original experiments used Ubuntu 20.04.1 LTS, Mininet 2.3.0, Open vSwitch and (for task 3) Ryu 4.34. Run these commands only in a dedicated Mininet test environment.

```sh
sudo mn --custom custom_topology.py --topo custom --switch ovsbr
sudo mn --custom congestion_topology.py --topo congestion --link tc --switch ovsbr
```

For task 3, start the Ryu controller and then launch the redundant topology in a separate terminal:
```sh
ryu-manager --ofp-listen-host 127.0.0.1 --ofp-tcp-listen-port 6653 task3_controller.py
sudo python3 task3_topology.py
```

## Original experiment observations

| Queue management | TCP receiver (Mb/s) | UDP receiver (Mb/s) | Average RTT (ms) |
| --- | ---: | ---: | ---: |
| FIFO | 2.07 | 8.42 | 63.683 |
| SFQ | 5.12 | 4.27 | 4.699 |
| FQ-CoDel | 5.47 | 5.39 | 1.249 |

FQ-CoDel recorded 54% UDP loss in that run, so the lower delay should be considered alongside packet loss. In the failover test, 160 of 161 ICMP probes received replies. The observed interval from failure trigger to the next successful reply was 80.495 ms, not a direct measurement of controller convergence alone.

These are measurements from the original coursework report, not new benchmarks. The four Python listings were recovered from that report and passed syntax checks. Mininet and Ryu are not installed in the current review environment, so the network experiments were not rerun.

## Assignment report

[Read my original Mininet assignment report (PDF)](assignment-report.pdf) for the complete experiment setup, commands, screenshots and results.
