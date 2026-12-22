[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/D2A32CKYI4)

[English](README.md) | [Čeština](README.cs.md)

# GNS3-learning-containers

A collection of Docker images for GNS3, designed for building network
topologies and learning about addressing, routing, firewalls, DNS, DHCP, and
other network services. The containers represent computers and routers in a
simulated network. Connect their interfaces in a GNS3 project and configure
them from inside the containers.

These containers are also used in the prebuilt student VM described in the
[NahodnejOtaku/GNS3-learning-VM](https://github.com/NahodnejOtaku/GNS3-learning-VM).
The VM is based on Debian 13 with XFCE and includes GNS3 and VS Code. Its GNS3
setup includes a MikroTik CHR, templates for Linux client, server, and router
containers from this repository, and an Internet node for ISP simulations.
The VM repository also documents a script for setting up the simulated ISPs.

## Which image should I use?

| Image | Role in a topology | What you can do with it |
| --- | --- | --- |
| `network-base` | General-purpose network host or troubleshooting station. | Inspect addresses and routes, test reachability, capture traffic, and configure a firewall manually. Includes a desktop, terminal, Wireshark, tcpdump, ping, traceroute, mtr, nmap, dig/nslookup, netcat, curl/wget, an SSH client, OpenVPN, and Python with Scapy. No Firefox. |
| `network-client` | A workstation for accessing other devices and services. | Browse websites with Firefox ESR, connect to FTP with FileZilla, or use the command-line tools from `network-base`. Firefox opens a blank page; telemetry and studies are disabled. |
| `network-router` | A router between one or more subnets. | Configure interface addresses, connect network segments, and set up static or dynamic routing, NAT, a firewall, and DHCP/DNS. Includes FRR, WireGuard, dnsmasq, nftables, and network troubleshooting tools. |
| `network-server` | A host that provides services to clients. | Configure services for lab exercises, such as SSH, DNS (BIND), DHCP, web (nginx), FTP (vsftpd), email (Postfix), file sharing (Samba/NFS), or certificates (Easy-RSA). The required software is installed, but configure and start services according to the exercise. |

`network-client`, `network-router`, and `network-server` are based on
`network-base`, so they also include its desktop and troubleshooting tools.
Server programs are not preconfigured, ready-to-use services: installing the
image does not configure DNS zones, DHCP ranges, websites, or user accounts.

## Working with the containers in GNS3

1. Add clients, routers, and servers to the topology as required by the
   exercise. Each container has its own network environment; connect their
   interfaces with virtual links or through a network device in GNS3.
2. Set IP addresses and masks on the interfaces. To communicate between
   different subnets, configure routing on the routers. Connecting links alone
   does not assign addresses or routes.
3. Configure and start the required service on a server. Test it from a client
   with the appropriate tool, for example by opening a website in Firefox,
   looking up a name with `dig`, or testing connectivity with `ping` or `ssh`.
4. When something does not work, check the interface and IP address, routing
   table, firewall, and finally the service itself. Use Wireshark or tcpdump to
   inspect packet exchanges.

This helps you practice the difference between two computers having a
connection, having correctly configured addresses, knowing a route to another
subnet, and the destination actually providing the requested service.

## Network configuration

In `network-base`, `network-client`, and `network-server`, open **Network
Settings** from the desktop menu. Select an interface and configure IPv4 and
IPv6 independently: automatically (DHCP, and for IPv6 also SLAAC/DHCPv6) or
statically. Apply changes with the **Apply** button for the relevant address
family. Settings are saved and restored when the container starts. This tool
configures a network interface; it does not route between subnets or provide
DHCP to other devices.

The router provides **Router Settings**, which opens automatically when the
router image starts. Its sections serve the following purposes:

- **Interfaces & IP** – Add or remove IPv4/IPv6 addresses and bring interfaces
  up or down.
- **Network settings** – Configure an interface to use automatic or static IP
  settings, a default gateway, and DNS.
- **Bridges** – Create a Linux bridge and attach interfaces to it.
- **Routing (Static & FRR)** – Add static routes or use FRR for dynamic
  routing; example templates are provided for OSPF, RIP, and RIPng.
- **NAT** – Configure SNAT/masquerading and DNAT rules.
- **Firewall** – Configure a stateful nftables firewall, allowed-traffic rules,
  and view rules and active connections.
- **DHCP & DNS (dnsmasq)** – Configure a DHCP range, upstream DNS, local DNS
  records, and query forwarding.
- **Terminal**, **Files**, and **Wireshark** – Use a terminal, browse files,
  and capture packets directly on the router.

IP forwarding is enabled at startup in the router image, allowing it to
forward packets between interfaces. This alone does not ensure that traffic
can pass between networks: addresses and routes must still be configured, and
the firewall or NAT may also need adjustment.

## Inspecting traffic and using the firewall

In a terminal, use these Bash aliases to quickly capture packets on `eth0`:

```sh
capture          # all traffic
capture-dns      # DNS
capture-dhcp     # DHCP
capture-http     # HTTP
capture-https    # HTTPS
capture-ospf     # OSPF
```

The alias runs tcpdump and displays packets in the terminal; stop it with
`Ctrl+C`. For another interface or more detailed filters, run `tcpdump`
directly or use the Wireshark GUI.

The firewall is disabled when containers start. In the base image, control it
with the `lab` command:

```sh
lab firewall enable   # load the default nftables rules
lab firewall status   # display the current rules
lab firewall reset    # clear the rules and reload the defaults
lab firewall disable  # clear the rules
```

The default rules allow outgoing traffic and established/related connections;
other new incoming traffic and forwarded traffic are blocked. SSH, VNC ports
5900–5999, DHCP replies, and DNS replies are also allowed. The router also has
a firewall configurable through **Router Settings**. The
`lab-network-reset` command removes the configuration from `eth0` and releases
its DHCP lease.

## Building the images

Docker is required to build the images. From the repository root, build the
base image first, then build whichever images you want to use in GNS3:

```sh
docker build -t network-base ./network-base
docker build -t network-client ./network-client
docker build -t network-router ./network-router
docker build -t network-server ./network-server
```

In GNS3, create Docker containers using the corresponding image names.
Configure the topology, interfaces, and links in your GNS3 project. If you
change `network-base`, rebuild all images derived from it.

## Preserving files

`/root` is declared as a Docker volume, so user files and saved network
settings may persist between starts depending on how GNS3 configures volumes
for the container. The Firefox cache is cleared at startup. Firewall and
network configuration commands change the state inside the container, so
verify after a restart whether the relevant settings were restored.

## License

This project is available under the [MIT License](LICENSE). When redistributing
or creating derivative works, retain the copyright notice and license text and
cite the source: <https://github.com/NahodnejOtaku/GNS3-learning-containers>.
