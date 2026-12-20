#!/usr/bin/env python3
import hashlib
import ipaddress
import json
import os
import re
import shutil
import signal
import subprocess
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

BACKUP_DIR = "/root/router-config"
DNSMASQ_CONF = "/etc/dnsmasq.d/router-settings.conf"
FRR_DAEMONS_FILE = "/etc/frr/daemons"
NFT_TABLE = "router_settings"
NETWORK_CONFIG_FILE = "/root/.config/webterm-network/config.json"

class RouterSettingsApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Router Settings")
        self.geometry("1080x740")
        self.minsize(900, 600)
        self.attributes("-fullscreen", True)
        self.bind("<F11>", self._toggle_fullscreen)
        self.bind("<Escape>", lambda _event: self.attributes("-fullscreen", False))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.terminal_process = None
        self._build_layout()
        self.refresh_all_combos()
        self.refresh_interfaces()
        self.refresh_routes()
        self._refresh_fw_all()
        self.load_dnsmasq_preview()

    # -------------------- Shared helpers --------------------

    def run_cmd(self, args, dry_run=False, show_in_cli=True, timeout=15):
        cmd_str = " ".join(args)
        if show_in_cli:
            self.log_cli(f"[{'PREVIEW' if dry_run else 'EXEC'}] {cmd_str}")

        if dry_run:
            return 0, "", ""

        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if show_in_cli:
                if proc.stdout.strip():
                    self.log_cli(proc.stdout.strip())
                if proc.returncode != 0 and proc.stderr.strip():
                    self.log_cli(f"ERR ({proc.returncode}): {proc.stderr.strip()}")
            return proc.returncode, proc.stdout, proc.stderr
        except FileNotFoundError:
            msg = f"Command not found: {args[0]}"
            if show_in_cli:
                self.log_cli(f"ERR: {msg}")
            return 127, "", msg
        except Exception as exc:
            if show_in_cli:
                self.log_cli(f"ERR: {exc}")
            return 1, "", str(exc)

    def _run_network_cmd(self, args, timeout=15, show_in_cli=True):
        rc, output, error = self.run_cmd(args, timeout=timeout, show_in_cli=show_in_cli)
        if rc != 0:
            raise RuntimeError(error.strip() or output.strip() or f"Command failed: {' '.join(args)}")
        return output

    def log_cli(self, text):
        if not hasattr(self, "cli_text"):
            return
        self.cli_text.configure(state="normal")
        self.cli_text.insert("end", text + "\n")
        self.cli_text.see("end")
        self.cli_text.configure(state="disabled")

    def clear_cli(self):
        self.cli_text.configure(state="normal")
        self.cli_text.delete("1.0", "end")
        self.cli_text.configure(state="disabled")

    def _toggle_fullscreen(self, _event=None):
        self.attributes("-fullscreen", not self.attributes("-fullscreen"))

    def get_interface_names(self):
        rc, out, _ = self.run_cmd(["ip", "-j", "link", "show"], show_in_cli=False)
        names = []
        if rc == 0 and out.strip():
            try:
                for item in json.loads(out):
                    if "ifname" in item:
                        names.append(item["ifname"])
            except json.JSONDecodeError:
                pass
        return names

    def refresh_all_combos(self):
        ifnames = self.get_interface_names()
        for combo in (self.iface_combo, self.route_dev, self.wan_iface, self.dhcp_iface):
            combo["values"] = ifnames
            if ifnames and not combo.get():
                combo.set(ifnames[0])

    # -------------------- Main layout --------------------

    def _build_layout(self):
        top_bar = ttk.Frame(self, padding=(8, 6))
        top_bar.pack(fill="x")

        ttk.Label(
            top_bar,
            text="ROUTER SETTINGS",
            font=("TkDefaultFont", 12, "bold"),
        ).pack(side="left")

        ttk.Label(
            top_bar,
            text="  |  IPv4/IPv6 · iproute2 · nftables · FRR · dnsmasq · conntrack",
            foreground="#555555",
        ).pack(side="left")

        ttk.Button(
            top_bar,
            text="Save configuration (/root/router-config)",
            command=self.save_snapshot,
        ).pack(side="right")

        main_paned = ttk.PanedWindow(self, orient="vertical")
        main_paned.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.notebook = ttk.Notebook(main_paned)
        main_paned.add(self.notebook, weight=3)

        cli_frame = ttk.LabelFrame(main_paned, text="Live CLI / Command output", padding=6)
        main_paned.add(cli_frame, weight=1)

        cli_ctrl = ttk.Frame(cli_frame)
        cli_ctrl.pack(fill="x", pady=(0, 4))
        ttk.Button(cli_ctrl, text="Clear console", command=self.clear_cli).pack(side="right")

        self.cli_text = tk.Text(
            cli_frame,
            height=8,
            bg="#14171a",
            fg="#d8dee9",
            insertbackground="#ffffff",
            font=("DejaVu Sans Mono", 9),
            state="disabled",
            wrap="word",
        )
        self.cli_text.pack(fill="both", expand=True)

        self.tab_ifaces = ttk.Frame(self.notebook, padding=8)
        self.tab_routing = ttk.Frame(self.notebook, padding=8)
        self.tab_nat = ttk.Frame(self.notebook, padding=8)
        self.tab_firewall = ttk.Frame(self.notebook, padding=8)
        self.tab_dhcp_dns = ttk.Frame(self.notebook, padding=8)
        self.tab_network = ttk.Frame(self.notebook, padding=8)
        self.tab_bridges = ttk.Frame(self.notebook, padding=8)
        self.tab_terminal = ttk.Frame(self.notebook, padding=8)
        self.tab_files = ttk.Frame(self.notebook, padding=8)
        self.tab_wireshark = ttk.Frame(self.notebook, padding=8)

        self.notebook.add(self.tab_ifaces, text="Interfaces & IP")
        self.notebook.add(self.tab_network, text="Network settings")
        self.notebook.add(self.tab_bridges, text="Bridges")
        self.notebook.add(self.tab_routing, text="Routing (Static & FRR)")
        self.notebook.add(self.tab_nat, text="NAT")
        self.notebook.add(self.tab_firewall, text="Firewall")
        self.notebook.add(self.tab_dhcp_dns, text="DHCP & DNS (dnsmasq)")
        self.notebook.add(self.tab_terminal, text="Terminal")
        self.notebook.add(self.tab_files, text="Files")
        self.notebook.add(self.tab_wireshark, text="Wireshark")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_notebook_tab_changed)

        self._build_interfaces_tab()
        self._build_network_tab()
        self._build_bridge_tab()
        self._build_routing_tab()
        self._build_nat_tab()
        self._build_firewall_tab()
        self._build_dhcp_dns_tab()
        self._build_tool_tabs()
    def _show_message(self, message_type, title, text, **kwargs):
        getattr(messagebox, message_type)(title, text, parent=self, **kwargs)

    # -------------------- 1. Interfaces & IP --------------------

    def _build_interfaces_tab(self):
        ctrl = ttk.LabelFrame(self.tab_ifaces, text="Manage IPv4/IPv6 addresses and interface state", padding=8)
        ctrl.pack(fill="x", pady=(0, 8))

        ttk.Label(ctrl, text="Interface:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.iface_combo = ttk.Combobox(ctrl, width=14)
        self.iface_combo.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(ctrl, text="IP/CIDR (IPv4 or IPv6):").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.ip_entry = ttk.Entry(ctrl, width=26)
        self.ip_entry.grid(row=0, column=3, padx=4, pady=4)
        self.ip_entry.insert(0, "10.0.0.1/24")

        ttk.Button(ctrl, text="+ Add IP", command=self.add_ip).grid(row=0, column=4, padx=4, pady=4)
        ttk.Button(ctrl, text="- Remove IP", command=self.del_ip).grid(row=0, column=5, padx=4, pady=4)
        ttk.Button(ctrl, text="Link UP", command=lambda: self.set_link("up")).grid(row=0, column=6, padx=4, pady=4)
        ttk.Button(ctrl, text="Link DOWN", command=lambda: self.set_link("down")).grid(row=0, column=7, padx=4, pady=4)
        ttk.Button(ctrl, text="Refresh", command=self.refresh_interfaces).grid(row=0, column=8, padx=4, pady=4)

        cols = ("iface", "state", "mac", "addresses")
        self.iface_tree = ttk.Treeview(self.tab_ifaces, columns=cols, show="headings", height=12)
        self.iface_tree.heading("iface", text="Interface")
        self.iface_tree.heading("state", text="State")
        self.iface_tree.heading("mac", text="MAC")
        self.iface_tree.heading("addresses", text="IPv4 / IPv6 addresses")
        self.iface_tree.column("iface", width=120)
        self.iface_tree.column("state", width=90)
        self.iface_tree.column("mac", width=150)
        self.iface_tree.column("addresses", width=600)
        self.iface_tree.pack(fill="both", expand=True)
        self.iface_tree.bind("<<TreeviewSelect>>", self._on_iface_select)

    def _on_iface_select(self, _event):
        sel = self.iface_tree.selection()
        if not sel:
            return
        vals = self.iface_tree.item(sel[0], "values")
        self.iface_combo.set(vals[0])
        addrs = [a.strip() for a in vals[3].split(",") if a.strip()]
        if addrs:
            self.ip_entry.delete(0, "end")
            self.ip_entry.insert(0, addrs[0])

    def refresh_interfaces(self):
        for row in self.iface_tree.get_children():
            self.iface_tree.delete(row)

        rc, out, _ = self.run_cmd(["ip", "-j", "addr", "show"], show_in_cli=False)
        ifnames = []
        if rc == 0 and out.strip():
            try:
                data = json.loads(out)
                for item in data:
                    name = item.get("ifname", "?")
                    ifnames.append(name)
                    state = item.get("operstate", "UNKNOWN")
                    mac = item.get("address", "")
                    addrs = []
                    for addr_info in item.get("addr_info", []):
                        local = addr_info.get("local")
                        prefix = addr_info.get("prefixlen")
                        if local and prefix is not None:
                            addrs.append(f"{local}/{prefix}")
                    self.iface_tree.insert("", "end", values=(name, state, mac, ", ".join(addrs)))
            except json.JSONDecodeError:
                pass

        self.iface_combo["values"] = ifnames
        if ifnames and not self.iface_combo.get():
            self.iface_combo.set(ifnames[0])
        if hasattr(self, "network_iface_combo"):
            self.network_iface_combo["values"] = [name for name in ifnames if name != "lo"]
            if self.network_iface.get() not in self.network_iface_combo["values"]:
                self.network_iface.set(
                    self.network_iface_combo["values"][0]
                    if self.network_iface_combo["values"]
                    else ""
                )
            self.refresh_network_config()
        if hasattr(self, "bridge_ports"):
            self._refresh_bridge_ports()

    def _build_network_tab(self):
        interface_frame = ttk.LabelFrame(self.tab_network, text="Interface", padding=8)
        interface_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(interface_frame, text="Configure interface:").pack(side="left", padx=(0, 8))
        self.network_iface = tk.StringVar()
        self.network_iface_combo = ttk.Combobox(
            interface_frame,
            textvariable=self.network_iface,
            width=16,
            state="readonly",
        )
        self.network_iface_combo.pack(side="left")
        self.network_iface_combo.bind("<<ComboboxSelected>>", lambda _event: self.refresh_network_config())
        ttk.Button(
            interface_frame,
            text="Refresh",
            command=self.refresh_network_config,
        ).pack(side="left", padx=8)

        self.network_notebook = ttk.Notebook(self.tab_network)
        self.network_notebook.pack(fill="both", expand=True)
        self.ipv4_tab = ttk.Frame(self.network_notebook, padding=12)
        self.ipv6_tab = ttk.Frame(self.network_notebook, padding=12)
        self.network_notebook.add(self.ipv4_tab, text="IPv4")
        self.network_notebook.add(self.ipv6_tab, text="IPv6")

        self.ipv4_mode = tk.StringVar(value="dhcp")
        ttk.Radiobutton(
            self.ipv4_tab,
            text="Obtain address automatically (DHCP client)",
            variable=self.ipv4_mode,
            value="dhcp",
        ).pack(anchor="w")
        ttk.Radiobutton(
            self.ipv4_tab,
            text="Static IPv4 address",
            variable=self.ipv4_mode,
            value="static",
        ).pack(anchor="w", pady=(2, 8))
        self.ipv4_address = tk.StringVar()
        self.ipv4_gateway = tk.StringVar()
        self.ipv4_dns = tk.StringVar()
        ipv4_form = ttk.Frame(self.ipv4_tab)
        ipv4_form.pack(fill="x")
        self.ipv4_entries = self._network_fields(
            ipv4_form,
            [
                ("IP address/CIDR", self.ipv4_address),
                ("Default gateway", self.ipv4_gateway),
                ("DNS servers", self.ipv4_dns),
            ],
        )
        self.ipv4_mode.trace_add("write", lambda *_args: self._toggle_network_entries(4))
        ttk.Button(self.ipv4_tab, text="Apply IPv4", command=self.apply_ipv4_config).pack(
            anchor="w", pady=(10, 4)
        )
        self.ipv4_status = tk.StringVar()
        ttk.Label(
            self.ipv4_tab,
            textvariable=self.ipv4_status,
            justify="left",
            wraplength=800,
        ).pack(anchor="w", pady=(8, 0))

        self.ipv6_mode = tk.StringVar(value="slaac")
        for label, value in (
            ("Static IPv6 address", "static"),
            ("SLAAC (Router Advertisement)", "slaac"),
            ("DHCPv6 (gateway from RA)", "dhcp6"),
        ):
            ttk.Radiobutton(
                self.ipv6_tab,
                text=label,
                variable=self.ipv6_mode,
                value=value,
            ).pack(anchor="w")
        self.ipv6_address = tk.StringVar()
        self.ipv6_prefix = tk.StringVar(value="64")
        self.ipv6_gateway = tk.StringVar()
        self.ipv6_dns = tk.StringVar()
        ipv6_form = ttk.Frame(self.ipv6_tab)
        ipv6_form.pack(fill="x")
        self.ipv6_entries = self._network_fields(
            ipv6_form,
            [
                ("IPv6 address", self.ipv6_address),
                ("Prefix", self.ipv6_prefix),
                ("Default gateway", self.ipv6_gateway),
                ("DNS servers", self.ipv6_dns),
            ],
        )
        self.ipv6_mode.trace_add("write", lambda *_args: self._toggle_network_entries(6))
        ttk.Button(self.ipv6_tab, text="Apply IPv6", command=self.apply_ipv6_config).pack(
            anchor="w", pady=(10, 4)
        )
        self.ipv6_status = tk.StringVar()
        ttk.Label(
            self.ipv6_tab,
            textvariable=self.ipv6_status,
            justify="left",
            wraplength=800,
        ).pack(anchor="w", pady=(8, 0))

    @staticmethod
    def _network_fields(parent, fields):
        entries = []
        for row, (label, variable) in enumerate(fields):
            ttk.Label(parent, text=label + ":").grid(
                row=row, column=0, sticky="w", padx=(0, 12), pady=4
            )
            entry = ttk.Entry(parent, textvariable=variable, width=48)
            entry.grid(row=row, column=1, sticky="ew", pady=4)
            entries.append(entry)
        parent.columnconfigure(1, weight=1)
        return entries

    def _toggle_network_entries(self, family):
        mode = self.ipv4_mode.get() if family == 4 else self.ipv6_mode.get()
        enabled = mode == "static"
        for entry in self.ipv4_entries if family == 4 else self.ipv6_entries:
            entry.configure(state="normal" if enabled else "disabled")

    def _read_network_config(self):
        try:
            with open(NETWORK_CONFIG_FILE, "r", encoding="utf-8") as config_file:
                data = json.load(config_file)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as exc:
            self.log_cli(f"ERR: Could not load saved network settings: {exc}")
            return {}

    def _save_network_family(self, iface, family, config):
        data = self._read_network_config()
        interface_config = data.get(iface)
        if not isinstance(interface_config, dict):
            interface_config = {}
        interface_config[f"ipv{family}"] = config
        data[iface] = interface_config
        os.makedirs(os.path.dirname(NETWORK_CONFIG_FILE), exist_ok=True)
        temporary_path = NETWORK_CONFIG_FILE + ".tmp"
        with open(temporary_path, "w", encoding="utf-8") as config_file:
            json.dump(data, config_file, indent=2, ensure_ascii=False)
        os.replace(temporary_path, NETWORK_CONFIG_FILE)

    def _dhclient_pids(self, iface, family):
        pids = []
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                with open(f"/proc/{name}/cmdline", "rb") as cmdline_file:
                    args = [
                        part.decode(errors="replace")
                        for part in cmdline_file.read().split(b"\0")
                        if part
                    ]
                if (
                    args
                    and os.path.basename(args[0]) == "dhclient"
                    and iface in args[1:]
                    and ("-6" in args) == (family == 6)
                ):
                    pids.append(int(name))
            except (OSError, ValueError):
                continue
        return pids

    def _stop_dhclient(self, iface, family):
        for pid in self._dhclient_pids(iface, family):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                continue
        for _ in range(20):
            if not self._dhclient_pids(iface, family):
                break
            time.sleep(0.1)
        if self._dhclient_pids(iface, family):
            raise RuntimeError(f"Could not stop the DHCPv{family} client for {iface}")
        suffix = "6" if family == 6 else "4"
        try:
            os.unlink(f"/run/dhclient{suffix}-{iface}.pid")
        except FileNotFoundError:
            pass

    def _clear_default_routes(self, iface, family, preserve_ra=False):
        flag = "-6" if family == 6 else "-4"
        rc, output, error = self.run_cmd(
            ["ip", flag, "-j", "route", "show", "default"],
            show_in_cli=False,
        )
        if rc != 0:
            raise RuntimeError(error or "Could not read the default routes.")
        for route in json.loads(output or "[]"):
            if route.get("dev") != iface or (preserve_ra and route.get("protocol") == "ra"):
                continue
            args = ["ip", flag, "route", "del", "default"]
            if route.get("gateway"):
                args.extend(["via", route["gateway"]])
            args.extend(["dev", iface])
            rc, _, error = self.run_cmd(args, show_in_cli=False)
            if rc != 0:
                raise RuntimeError(error.strip() or f"Could not delete route: {' '.join(args)}")

    @staticmethod
    def _dns_servers():
        try:
            with open("/etc/resolv.conf", "r", encoding="utf-8") as resolver:
                return [
                    line.split()[1]
                    for line in resolver
                    if line.strip().startswith("nameserver ") and len(line.split()) > 1
                ]
        except OSError:
            return []

    def _set_family_dns(self, family, servers):
        other_servers = []
        for server in self._dns_servers():
            try:
                if ipaddress.ip_address(server).version != family:
                    other_servers.append(server)
            except ValueError:
                continue
        with open("/etc/resolv.conf", "w", encoding="utf-8") as resolver:
            for server in other_servers + servers:
                resolver.write(f"nameserver {server}\n")

    def _refresh_network_status(self, iface, saved):
        rc4, output4, _ = self.run_cmd(
            ["ip", "-j", "-4", "addr", "show", "dev", iface], show_in_cli=False
        )
        rows4 = json.loads(output4 or "[]") if rc4 == 0 else []
        addresses4 = [
            item
            for row in rows4
            for item in row.get("addr_info", [])
            if item.get("family") == "inet"
        ]
        rc4_route, output4_route, _ = self.run_cmd(
            ["ip", "-j", "-4", "route", "show", "default"], show_in_cli=False
        )
        routes4 = json.loads(output4_route or "[]") if rc4_route == 0 else []
        gateway4 = next((route.get("gateway", "") for route in routes4 if route.get("dev") == iface), "")
        dns4 = [server for server in self._dns_servers() if ipaddress.ip_address(server).version == 4]
        active4 = bool(self._dhclient_pids(iface, 4))

        config4 = saved.get("ipv4", {}) if isinstance(saved.get("ipv4"), dict) else {}
        address4 = addresses4[0] if addresses4 else {}
        live4 = config4.get("mode") or ("dhcp" if active4 else "static")
        self.ipv4_mode.set(live4)
        self.ipv4_address.set(
            f"{config4.get('ip')}/{ipaddress.IPv4Network('0.0.0.0/' + config4.get('mask', '255.255.255.0')).prefixlen}"
            if live4 == "static" and config4.get("ip")
            else (
                f"{address4.get('local', '')}/{address4.get('prefixlen', '')}".rstrip("/")
                if address4
                else ""
            )
        )
        self.ipv4_gateway.set(config4.get("gw", gateway4) if live4 == "static" else gateway4)
        self.ipv4_dns.set(
            ", ".join(config4.get("dns") or dns4) if live4 == "static" else ", ".join(dns4)
        )
        self.ipv4_status.set(
            f"Address: {address4.get('local', 'not configured')}\n"
            f"Gateway: {gateway4 or 'not configured'}\n"
            f"DHCP client: {'active' if active4 else 'inactive'}"
        )

        rc6, output6, _ = self.run_cmd(
            ["ip", "-j", "-6", "addr", "show", "dev", iface], show_in_cli=False
        )
        rows6 = json.loads(output6 or "[]") if rc6 == 0 else []
        addresses6 = [
            item
            for row in rows6
            for item in row.get("addr_info", [])
            if item.get("family") == "inet6"
        ]
        global6 = [
            item for item in addresses6
            if item.get("scope") != "link"
            and not ipaddress.IPv6Address(item["local"]).is_link_local
        ]
        rc6_route, output6_route, _ = self.run_cmd(
            ["ip", "-j", "-6", "route", "show", "default"], show_in_cli=False
        )
        routes6 = json.loads(output6_route or "[]") if rc6_route == 0 else []
        gateway6 = next((route.get("gateway", "") for route in routes6 if route.get("dev") == iface), "")
        dns6 = [server for server in self._dns_servers() if ipaddress.ip_address(server).version == 6]
        active6 = bool(self._dhclient_pids(iface, 6))
        try:
            accept_ra = open(f"/proc/sys/net/ipv6/conf/{iface}/accept_ra", encoding="ascii").read().strip()
            autoconf = open(f"/proc/sys/net/ipv6/conf/{iface}/autoconf", encoding="ascii").read().strip()
        except OSError:
            accept_ra, autoconf = "0", "0"

        config6 = saved.get("ipv6", {}) if isinstance(saved.get("ipv6"), dict) else {}
        live6 = config6.get("mode") or (
            "dhcp6" if active6 else ("slaac" if accept_ra != "0" and autoconf != "0" else "static")
        )
        self.ipv6_mode.set(live6)
        address6 = global6[0] if global6 else {}
        saved_address6 = config6.get("ip") if live6 == "static" else ""
        self.ipv6_address.set(saved_address6 or address6.get("local", ""))
        self.ipv6_prefix.set(
            str(config6.get("prefix", "64"))
            if live6 == "static" and config6.get("prefix")
            else str(address6.get("prefixlen", 64))
        )
        self.ipv6_gateway.set(config6.get("gw", gateway6) if live6 == "static" else gateway6)
        self.ipv6_dns.set(
            ", ".join(config6.get("dns") or dns6) if live6 == "static" else ", ".join(dns6)
        )
        self.ipv6_status.set(
            "IPv6 addresses:\n"
            + ("\n".join(f"{item['local']}/{item['prefixlen']}" for item in addresses6) or "none")
            + f"\nGateway: {gateway6 or 'not configured'}"
            + f"\nDHCPv6 client: {'active' if active6 else 'inactive'}"
        )
        self._toggle_network_entries(4)
        self._toggle_network_entries(6)

    def refresh_network_config(self):
        iface = self.network_iface.get()
        if not iface:
            self.ipv4_status.set("Select a network interface.")
            self.ipv6_status.set("Select a network interface.")
            return
        config = self._read_network_config().get(iface, {})
        try:
            self._refresh_network_status(iface, config if isinstance(config, dict) else {})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self.ipv4_status.set(f"Configuration load error: {exc}")
            self.ipv6_status.set(f"Configuration load error: {exc}")

    def _validated_dns(self, value, family):
        servers = [item for item in re.split(r"[,;\s]+", value.strip()) if item]
        for server in servers:
            if ipaddress.ip_address(server).version != family:
                raise ValueError(f"DNS server {server} is not an IPv{family} address.")
        return servers

    def _start_dhclient(self, iface, family):
        suffix = "6" if family == 6 else "4"
        os.makedirs("/var/lib/dhcp", exist_ok=True)
        rc, output, error = self.run_cmd(
            [
                "dhclient", f"-{family}", "-v", "-1",
                "-pf", f"/run/dhclient{suffix}-{iface}.pid",
                "-lf", f"/var/lib/dhcp/dhclient{suffix}-{iface}.leases",
                iface,
            ],
            timeout=35,
        )
        if rc != 0:
            raise RuntimeError(error.strip() or output.strip() or f"The DHCPv{family} server did not respond.")

    def apply_ipv4_config(self):
        iface = self.network_iface.get()
        if iface not in self.get_interface_names():
            self._show_message("showwarning", "Missing interface", "Select a network interface.")
            return
        try:
            address = gateway = dns = None
            if self.ipv4_mode.get() == "static":
                address = ipaddress.IPv4Interface(self.ipv4_address.get().strip())
                gateway = self.ipv4_gateway.get().strip()
                if gateway:
                    ipaddress.IPv4Address(gateway)
                dns = self._validated_dns(self.ipv4_dns.get(), 4)
            self._stop_dhclient(iface, 4)
            self._clear_default_routes(iface, 4)
            if self.ipv4_mode.get() == "dhcp":
                self._run_network_cmd(["ip", "-4", "addr", "flush", "dev", iface])
                self._run_network_cmd(["ip", "link", "set", iface, "up"])
                self._start_dhclient(iface, 4)
                config = {"mode": "dhcp", "ip": "", "mask": "255.255.255.0", "gw": "", "dns": []}
            else:
                self._run_network_cmd(["ip", "-4", "addr", "flush", "dev", iface])
                self._run_network_cmd(["ip", "-4", "addr", "add", str(address), "dev", iface])
                self._run_network_cmd(["ip", "link", "set", iface, "up"])
                if gateway:
                    self._run_network_cmd(["ip", "-4", "route", "replace", "default", "via", gateway, "dev", iface])
                self._set_family_dns(4, dns)
                config = {
                    "mode": "static",
                    "ip": str(address.ip),
                    "mask": str(address.network.netmask),
                    "gw": gateway,
                    "dns": dns,
                }
            self._save_network_family(iface, 4, config)
            self.refresh_interfaces()
            self._show_message(
                "showinfo",
                "Done",
                f"IPv4 settings for {iface} were applied and saved.",
            )
        except (OSError, ValueError, RuntimeError) as exc:
            self.refresh_network_config()
            self._show_message("showerror", "IPv4 configuration error", str(exc))

    def _set_ipv6_sysctl(self, iface, key, value):
        path = f"/proc/sys/net/ipv6/conf/{iface}/{key}"
        try:
            with open(path, "w", encoding="ascii") as sysctl_file:
                sysctl_file.write(str(value))
        except OSError as exc:
            raise RuntimeError(f"Could not set {path}={value}: {exc}") from exc

    def _clear_global_ipv6(self, iface):
        rc, output, error = self.run_cmd(
            ["ip", "-j", "-6", "addr", "show", "dev", iface],
            show_in_cli=False,
        )
        if rc != 0:
            raise RuntimeError(error or "Could not read IPv6 addresses.")
        for row in json.loads(output or "[]"):
            for address in row.get("addr_info", []):
                if address.get("scope") == "link" or ipaddress.IPv6Address(address["local"]).is_link_local:
                    continue
                self._run_network_cmd(
                    [
                        "ip", "-6", "addr", "del",
                        f"{address['local']}/{address['prefixlen']}", "dev", iface,
                    ],
                    show_in_cli=False,
                )

    def _solicit_ipv6_router(self, iface):
        from scapy.all import Ether, ICMPv6ND_RS, IPv6, sendp

        packet = (
            Ether(dst="33:33:00:00:00:02")
            / IPv6(dst="ff02::2", hlim=255)
            / ICMPv6ND_RS()
        )
        sendp(packet, iface=iface, verbose=False)

    def apply_ipv6_config(self):
        iface = self.network_iface.get()
        if iface not in self.get_interface_names():
            self._show_message("showwarning", "Missing interface", "Select a network interface.")
            return
        try:
            mode = self.ipv6_mode.get()
            address = gateway = dns = None
            if mode == "static":
                address = ipaddress.IPv6Interface(
                    f"{self.ipv6_address.get().strip()}/{self.ipv6_prefix.get().strip()}"
                )
                if address.ip.is_link_local or address.ip.is_multicast or address.ip.is_unspecified:
                    raise ValueError("The static address must be a unicast IPv6 address (not link-local).")
                gateway = self.ipv6_gateway.get().strip()
                if gateway:
                    ipaddress.IPv6Address(gateway)
                dns = self._validated_dns(self.ipv6_dns.get(), 6)
            self._stop_dhclient(iface, 6)
            self._clear_default_routes(iface, 6, preserve_ra=mode in ("slaac", "dhcp6"))
            self._clear_global_ipv6(iface)
            self._run_network_cmd(["ip", "link", "set", iface, "up"])
            if mode == "static":
                self._set_ipv6_sysctl(iface, "accept_ra", 0)
                self._set_ipv6_sysctl(iface, "autoconf", 0)
                self._run_network_cmd(["ip", "-6", "addr", "add", str(address), "dev", iface])
                if gateway:
                    self._run_network_cmd(["ip", "-6", "route", "replace", "default", "via", gateway, "dev", iface])
                self._set_family_dns(6, dns)
                config = {
                    "mode": "static",
                    "ip": str(address.ip),
                    "prefix": str(address.network.prefixlen),
                    "gw": gateway,
                    "dns": dns,
                }
            elif mode == "slaac":
                self._set_ipv6_sysctl(iface, "accept_ra", 2)
                self._set_ipv6_sysctl(iface, "autoconf", 1)
                self._solicit_ipv6_router(iface)
                config = {
                    "mode": "slaac",
                    "ip": "",
                    "prefix": "64",
                    "gw": "",
                    "dns": [],
                }
            else:
                self._set_ipv6_sysctl(iface, "accept_ra", 2)
                self._set_ipv6_sysctl(iface, "autoconf", 0)
                self._solicit_ipv6_router(iface)
                self._start_dhclient(iface, 6)
                config = {"mode": "dhcp6", "ip": "", "prefix": "64", "gw": "", "dns": []}
            self._save_network_family(iface, 6, config)
            self.refresh_interfaces()
            self._show_message(
                "showinfo",
                "Done",
                f"IPv6 settings for {iface} were applied and saved.",
            )
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            self.refresh_network_config()
            self._show_message("showerror", "IPv6 configuration error", str(exc))

    def _build_tool_tabs(self):
        terminal_bar = ttk.Frame(self.tab_terminal)
        terminal_bar.pack(fill="x", pady=(0, 6))
        self.terminal_status = tk.StringVar(value="The terminal starts when its tab is opened.")
        ttk.Label(terminal_bar, textvariable=self.terminal_status).pack(side="left", fill="x", expand=True)
        ttk.Button(
            terminal_bar,
            text="Restart terminal",
            command=self._start_embedded_terminal,
        ).pack(side="right")
        self.terminal_host = ttk.Frame(self.tab_terminal)
        self.terminal_host.pack(fill="both", expand=True)
        self.terminal_host.bind("<Map>", lambda _event: self._start_embedded_terminal())

        ttk.Label(
            self.tab_wireshark,
            text="Wireshark opens in a separate window.",
        ).pack(anchor="w", pady=(0, 8))
        ttk.Button(
            self.tab_wireshark,
            text="Launch Wireshark",
            command=self._launch_wireshark,
        ).pack(anchor="w")

        self._build_file_browser()

    def _on_notebook_tab_changed(self, _event=None):
        if self.notebook.select() == str(self.tab_terminal):
            self.after_idle(self._start_embedded_terminal)

    def _start_embedded_terminal(self):
        if not self.terminal_host.winfo_exists():
            return
        if self.terminal_process and self.terminal_process.poll() is None:
            return
        try:
            window_id = self.terminal_host.winfo_id()
            self.terminal_process = subprocess.Popen(
                [
                    "xterm",
                    "-into",
                    f"0x{window_id:x}",
                    "-fa",
                    "DejaVu Sans Mono",
                    "-fs",
                    "10",
                    "-e",
                    "/bin/bash",
                    "--login",
                ]
            )
            self.terminal_status.set("The terminal is embedded in this tab.")
            self.after(500, self._check_terminal_process)
        except OSError as exc:
            self.terminal_status.set(f"Could not start terminal: {exc}")
            self.log_cli(f"ERR: {exc}")
            self._show_message("showerror", "Could not start terminal", str(exc))

    def _check_terminal_process(self):
        if self.terminal_process and self.terminal_process.poll() is not None:
            self.terminal_status.set("The terminal exited. Restart it with the button.")
            self.terminal_process = None
        elif self.terminal_process:
            self.after(1000, self._check_terminal_process)

    def _on_close(self):
        if self.terminal_process and self.terminal_process.poll() is None:
            self.terminal_process.terminate()
        self.destroy()

    def _build_file_browser(self):
        path_bar = ttk.Frame(self.tab_files)
        path_bar.pack(fill="x", pady=(0, 8))
        self.file_browser_path = tk.StringVar(value="/root")
        ttk.Button(path_bar, text="Up", command=self._go_to_parent_directory).pack(side="left", padx=(0, 6))
        path_entry = ttk.Entry(path_bar, textvariable=self.file_browser_path)
        path_entry.pack(side="left", fill="x", expand=True)
        path_entry.bind("<Return>", lambda _event: self._navigate_files())
        ttk.Button(path_bar, text="Go", command=self._navigate_files).pack(side="left", padx=6)
        ttk.Button(path_bar, text="Refresh", command=self._refresh_file_browser).pack(side="left")
        ttk.Button(path_bar, text="New file", command=lambda: self._create_file_entry("file")).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(
            path_bar,
            text="New folder",
            command=lambda: self._create_file_entry("directory"),
        ).pack(side="left", padx=(6, 0))

        split = ttk.PanedWindow(self.tab_files, orient="horizontal")
        split.pack(fill="both", expand=True)
        listing = ttk.Frame(split)
        preview = ttk.LabelFrame(split, text="File preview", padding=6)
        split.add(listing, weight=1)
        split.add(preview, weight=2)

        columns = ("kind", "size")
        self.file_tree = ttk.Treeview(listing, columns=columns, show="tree headings")
        self.file_tree.heading("#0", text="Name")
        self.file_tree.heading("kind", text="Type")
        self.file_tree.heading("size", text="Size")
        self.file_tree.column("#0", width=250)
        self.file_tree.column("kind", width=85, anchor="w")
        self.file_tree.column("size", width=95, anchor="e")
        tree_scroll = ttk.Scrollbar(listing, orient="vertical", command=self.file_tree.yview)
        self.file_tree.configure(yscrollcommand=tree_scroll.set)
        self.file_tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")
        self.file_tree.bind("<Double-1>", self._open_selected_file)
        self.file_tree.bind("<<TreeviewSelect>>", self._preview_selected_file)

        self.file_preview = tk.Text(preview, wrap="none", state="disabled")
        preview_scroll = ttk.Scrollbar(preview, orient="vertical", command=self.file_preview.yview)
        self.file_preview.configure(yscrollcommand=preview_scroll.set)
        preview_scroll.pack(side="right", fill="y")
        self.file_preview.pack(fill="both", expand=True)
        self.file_browser_status = tk.StringVar()
        ttk.Label(self.tab_files, textvariable=self.file_browser_status, anchor="w").pack(
            fill="x", pady=(6, 0)
        )
        self._navigate_files("/root")

    def _navigate_files(self, path=None):
        requested = path if path is not None else self.file_browser_path.get()
        target = os.path.abspath(os.path.expanduser(requested.strip() or "/root"))
        if not os.path.isdir(target):
            self._show_message(
                "showerror",
                "Invalid folder",
                f"Folder does not exist or is inaccessible:\n{target}",
            )
            return
        self.file_browser_path.set(target)
        self._refresh_file_browser()

    def _refresh_file_browser(self):
        directory = self.file_browser_path.get()
        try:
            with os.scandir(directory) as entries:
                items = []
                for entry in entries:
                    is_directory = entry.is_dir()
                    size = "" if is_directory else self._format_file_size(entry.stat().st_size)
                    items.append((not is_directory, entry.name.casefold(), entry.name, is_directory, size))
        except OSError as exc:
            self.file_browser_status.set(f"Cannot read {directory}: {exc}")
            self._show_message("showerror", "Folder read error", str(exc))
            return

        children = self.file_tree.get_children()
        if children:
            self.file_tree.delete(*children)
        for _, _, name, is_directory, size in sorted(items):
            self.file_tree.insert(
                "",
                "end",
                text=name,
                values=("Folder" if is_directory else "File", size),
            )
        self.file_browser_status.set(f"{directory} — {len(items)} items")
        self._set_file_preview("")

    @staticmethod
    def _format_file_size(size):
        units = ("B", "KB", "MB", "GB")
        value = float(size)
        for unit in units[:-1]:
            if value < 1024:
                return f"{value:.0f} {unit}"
            value /= 1024
        return f"{value:.1f} {units[-1]}"

    def _selected_file_path(self):
        selection = self.file_tree.selection()
        if not selection:
            return None
        name = self.file_tree.item(selection[0], "text")
        return os.path.join(self.file_browser_path.get(), name)

    def _open_selected_file(self, _event=None):
        selected_path = self._selected_file_path()
        if selected_path and os.path.isdir(selected_path):
            self._navigate_files(selected_path)
        elif selected_path:
            self._preview_selected_file()

    def _preview_selected_file(self, _event=None):
        selected_path = self._selected_file_path()
        if not selected_path:
            self._set_file_preview("")
            return
        if os.path.isdir(selected_path):
            self._set_file_preview("")
            return
        try:
            with open(selected_path, "rb") as file_handle:
                content = file_handle.read(1_048_577)
        except OSError as exc:
            self.file_browser_status.set(f"Cannot read {selected_path}: {exc}")
            self._show_message("showerror", "File read error", str(exc))
            return
        if b"\0" in content[:4096]:
            self._set_file_preview("Binary file — preview unavailable.")
            return
        truncated = len(content) > 1_048_576
        text = content[:1_048_576].decode("utf-8", errors="replace")
        if truncated:
            text += "\n\n[Preview truncated to 1 MiB.]"
        self._set_file_preview(text)

    def _set_file_preview(self, text):
        self.file_preview.configure(state="normal")
        self.file_preview.delete("1.0", "end")
        self.file_preview.insert("1.0", text)
        self.file_preview.configure(state="disabled")

    def _go_to_parent_directory(self):
        self._navigate_files(os.path.dirname(self.file_browser_path.get()))

    def _create_file_entry(self, kind):
        is_directory = kind == "directory"
        title = "Create folder" if is_directory else "Create file"
        prompt = "Folder name:" if is_directory else "File name:"
        name = simpledialog.askstring(title, prompt, parent=self)
        if name is None:
            return
        name = name.strip()
        if not name or name in (".", "..") or os.path.basename(name) != name or "\0" in name:
            self._show_message("showerror", "Invalid name", "Enter a single valid file or folder name.")
            return

        path = os.path.join(self.file_browser_path.get(), name)
        try:
            if is_directory:
                os.mkdir(path)
            else:
                with open(path, "x", encoding="utf-8"):
                    pass
        except OSError as exc:
            self._show_message("showerror", "Could not create item", str(exc))
            return

        self._refresh_file_browser()
        for item in self.file_tree.get_children():
            if self.file_tree.item(item, "text") == name:
                self.file_tree.selection_set(item)
                self.file_tree.see(item)
                break

    def _launch_wireshark(self):
        try:
            subprocess.Popen(["wireshark"])
            self.log_cli("[START] wireshark (separate window)")
        except OSError as exc:
            self.log_cli(f"ERR: {exc}")
            self._show_message("showerror", "Could not start application", str(exc))

    def add_ip(self):
        iface = self.iface_combo.get().strip()
        cidr = self.ip_entry.get().strip()
        if not iface or not cidr:
            self._show_message("showwarning", "Missing data", "Select an interface and enter an IP/CIDR.")
            return
        rc, _, _ = self.run_cmd(["ip", "addr", "add", cidr, "dev", iface])
        if rc == 0:
            self.refresh_interfaces()

    def del_ip(self):
        iface = self.iface_combo.get().strip()
        cidr = self.ip_entry.get().strip()
        if not iface or not cidr:
            self._show_message("showwarning", "Missing data", "Select an interface and enter an IP/CIDR.")
            return
        rc, _, _ = self.run_cmd(["ip", "addr", "del", cidr, "dev", iface])
        if rc == 0:
            self.refresh_interfaces()

    def set_link(self, state):
        iface = self.iface_combo.get().strip()
        if not iface:
            return
        rc, _, _ = self.run_cmd(["ip", "link", "set", "dev", iface, state])
        if rc == 0:
            self.refresh_interfaces()

    def _build_bridge_tab(self):
        form = ttk.LabelFrame(self.tab_bridges, text="Create a Linux bridge", padding=8)
        form.pack(fill="x", pady=(0, 8))

        ttk.Label(form, text="Bridge name:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.bridge_name = tk.StringVar(value="br0")
        ttk.Entry(form, textvariable=self.bridge_name, width=18).grid(
            row=0, column=1, padx=4, pady=4, sticky="w"
        )
        ttk.Label(form, text="Add interfaces (optional):").grid(
            row=1, column=0, columnspan=2, padx=4, pady=(8, 4), sticky="w"
        )

        port_frame = ttk.Frame(form)
        port_frame.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=4, pady=4)
        self.bridge_ports = tk.Listbox(
            port_frame,
            selectmode="multiple",
            exportselection=False,
            height=8,
        )
        self.bridge_ports.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(port_frame, orient="vertical", command=self.bridge_ports.yview)
        scrollbar.pack(side="right", fill="y")
        self.bridge_ports.configure(yscrollcommand=scrollbar.set)

        controls = ttk.Frame(form)
        controls.grid(row=3, column=0, columnspan=2, sticky="w", padx=4, pady=4)
        ttk.Button(controls, text="Refresh interfaces", command=self._refresh_bridge_ports).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(controls, text="Create bridge", command=self.create_bridge).pack(side="left")
        self.bridge_status = tk.StringVar(value="")
        ttk.Label(form, textvariable=self.bridge_status, wraplength=800).grid(
            row=4, column=0, columnspan=2, sticky="w", padx=4, pady=(6, 0)
        )
        form.columnconfigure(1, weight=1)
        self._refresh_bridge_ports()

    def _refresh_bridge_ports(self):
        rc, output, error = self.run_cmd(["ip", "-j", "link", "show"], show_in_cli=False)
        if rc != 0:
            self.bridge_status.set(f"Cannot load interfaces: {error.strip()}")
            return
        try:
            links = json.loads(output or "[]")
        except json.JSONDecodeError as exc:
            self.bridge_status.set(f"Invalid interface data: {exc}")
            return

        self.bridge_port_names = []
        self.bridge_ports.delete(0, "end")
        for link in links:
            name = link.get("ifname")
            is_bridge = link.get("linkinfo", {}).get("info_kind") == "bridge"
            if name and name != "lo" and not is_bridge and not link.get("master"):
                self.bridge_port_names.append(name)
                self.bridge_ports.insert("end", name)
        self.bridge_status.set(
            "Select zero or more unattached interfaces."
            if self.bridge_port_names
            else "No unattached interfaces available."
        )

    def create_bridge(self):
        name = self.bridge_name.get().strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", name):
            self._show_message(
                "showerror",
                "Invalid bridge name",
                "Use 1–15 letters, digits, dots, underscores or hyphens.",
            )
            return
        if name in self.get_interface_names():
            self._show_message(
                "showerror",
                "Bridge already exists",
                f"An interface named {name} already exists.",
            )
            return

        selected_ports = [
            self.bridge_port_names[index]
            for index in self.bridge_ports.curselection()
            if index < len(self.bridge_port_names)
        ]
        created = False
        try:
            self._run_network_cmd(["ip", "link", "add", "name", name, "type", "bridge"])
            created = True
            for iface in selected_ports:
                self._run_network_cmd(["ip", "link", "set", "dev", iface, "master", name])
            self._run_network_cmd(["ip", "link", "set", "dev", name, "up"])
        except RuntimeError as exc:
            if created:
                rc, _, rollback_error = self.run_cmd(["ip", "link", "del", name])
                if rc != 0:
                    self.log_cli(f"ERR: Bridge rollback failed: {rollback_error.strip()}")
            self._show_message("showerror", "Bridge creation failed", str(exc))
            return

        self.log_cli(f"[OK] Created bridge {name} with interfaces: {', '.join(selected_ports) or '(none)'}")
        self.refresh_interfaces()
        self.bridge_status.set(f"Bridge {name} created.")

    # -------------------- 2. Routing (Static & FRR) --------------------

    def _build_routing_tab(self):
        stat_frame = ttk.LabelFrame(self.tab_routing, text="Static routing (Linux kernel)", padding=8)
        stat_frame.pack(fill="x", pady=(0, 8))

        ttk.Label(stat_frame, text="Address family:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.route_family = ttk.Combobox(stat_frame, width=8, values=["IPv4", "IPv6"], state="readonly")
        self.route_family.grid(row=0, column=1, padx=4, pady=4)
        self.route_family.set("IPv4")
        self.route_family.bind("<<ComboboxSelected>>", lambda _e: self.refresh_routes())

        ttk.Label(stat_frame, text="Destination (CIDR / default):").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.route_dst = ttk.Entry(stat_frame, width=20)
        self.route_dst.grid(row=0, column=3, padx=4, pady=4)
        self.route_dst.insert(0, "10.20.0.0/24")

        ttk.Label(stat_frame, text="Next hop (gateway):").grid(row=0, column=4, padx=4, pady=4, sticky="w")
        self.route_gw = ttk.Entry(stat_frame, width=18)
        self.route_gw.grid(row=0, column=5, padx=4, pady=4)

        ttk.Label(stat_frame, text="Interface (optional):").grid(row=0, column=6, padx=4, pady=4, sticky="w")
        self.route_dev = ttk.Combobox(stat_frame, width=10)
        self.route_dev.grid(row=0, column=7, padx=4, pady=4)

        btn_row = ttk.Frame(stat_frame)
        btn_row.grid(row=1, column=0, columnspan=8, sticky="w", pady=(4, 0))
        ttk.Button(btn_row, text="+ Add route", command=self.add_route).pack(side="left", padx=2)
        ttk.Button(btn_row, text="- Delete route", command=self.del_route).pack(side="left", padx=2)
        ttk.Button(btn_row, text="Refresh table", command=self.refresh_routes).pack(side="left", padx=2)

        cols = ("dst", "gw", "dev", "protocol")
        self.route_tree = ttk.Treeview(self.tab_routing, columns=cols, show="headings", height=7)
        self.route_tree.heading("dst", text="Destination network")
        self.route_tree.heading("gw", text="Gateway")
        self.route_tree.heading("dev", text="Interface")
        self.route_tree.heading("protocol", text="Source / Protocol")
        self.route_tree.column("dst", width=240)
        self.route_tree.column("gw", width=200)
        self.route_tree.column("dev", width=110)
        self.route_tree.column("protocol", width=180)
        self.route_tree.pack(fill="both", expand=True, pady=(0, 8))
        self.route_tree.bind("<<TreeviewSelect>>", self._on_route_select)

        frr_frame = ttk.LabelFrame(self.tab_routing, text="Dynamic routing — FRR (vtysh)", padding=8)
        frr_frame.pack(fill="x")

        ttk.Label(frr_frame, text="FRR command:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.frr_cmd_entry = ttk.Entry(frr_frame, width=54)
        self.frr_cmd_entry.grid(row=0, column=1, padx=4, pady=4)
        self.frr_cmd_entry.insert(0, "show ip ospf neighbor")

        ttk.Button(frr_frame, text="Run vtysh", command=self.run_frr_cmd).grid(row=0, column=2, padx=4, pady=4)
        ttk.Button(frr_frame, text="Start / enable FRR daemons", command=self.start_frr_daemons).grid(
            row=0, column=3, padx=4, pady=4
        )

        tmpl_frame = ttk.Frame(frr_frame)
        tmpl_frame.grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Label(tmpl_frame, text="Templates:").pack(side="left", padx=(0, 6))
        ttk.Button(
            tmpl_frame,
            text="OSPF (10.0.0.0/24, area 0)",
            command=lambda: self._set_frr_template(
                "configure terminal\nrouter ospf\n network 10.0.0.0/24 area 0\nend\nshow ip ospf interface brief"
            ),
        ).pack(side="left", padx=2)
        ttk.Button(
            tmpl_frame,
            text="RIP v2 (10.0.0.0/24)",
            command=lambda: self._set_frr_template(
                "configure terminal\nrouter rip\n version 2\n network 10.0.0.0/24\nend\nshow ip rip status"
            ),
        ).pack(side="left", padx=2)
        ttk.Button(
            tmpl_frame,
            text="RIPng (IPv6)",
            command=lambda: self._set_frr_template(
                "configure terminal\nrouter ripng\n network fd00:10::/64\nend\nshow ipv6 ripng"
            ),
        ).pack(side="left", padx=2)
        ttk.Button(
            tmpl_frame,
            text="Show IP / IPv6 Route",
            command=lambda: self._set_frr_template(
                "show ip route\nshow ipv6 route" if self.route_family.get() == "IPv6" else "show ip route"
            ),
        ).pack(side="left", padx=2)

    def _on_route_select(self, _event):
        sel = self.route_tree.selection()
        if not sel:
            return
        dst, gw, dev, _ = self.route_tree.item(sel[0], "values")
        if dst:
            self.route_dst.delete(0, "end")
            self.route_dst.insert(0, dst)
        self.route_gw.delete(0, "end")
        if gw and gw != "-":
            self.route_gw.insert(0, gw)
        if dev and dev != "-":
            self.route_dev.set(dev)

    def _set_frr_template(self, text):
        self.frr_cmd_entry.delete(0, "end")
        self.frr_cmd_entry.insert(0, text.replace("\n", " ; "))

    def start_frr_daemons(self):
        if os.path.exists(FRR_DAEMONS_FILE):
            with open(FRR_DAEMONS_FILE, "r", encoding="utf-8") as f:
                content = f.read()
            for daemon in ("zebra", "ospfd", "ripd", "ripngd"):
                content = content.replace(f"{daemon}=no", f"{daemon}=yes")
            with open(FRR_DAEMONS_FILE, "w", encoding="utf-8") as f:
                f.write(content)
            self.log_cli(f"[UPDATE] {FRR_DAEMONS_FILE} (zebra, ospfd, ripd, ripngd = yes)")

        if os.path.exists("/usr/lib/frr/frrinit.sh"):
            self.run_cmd(["/usr/lib/frr/frrinit.sh", "start"])
        elif shutil.which("service"):
            self.run_cmd(["service", "frr", "start"])
        else:
            self.log_cli("ERR: No script found to start FRR.")

    def refresh_routes(self):
        for row in self.route_tree.get_children():
            self.route_tree.delete(row)
        self.route_dev["values"] = self.get_interface_names()

        flag = "-6" if self.route_family.get() == "IPv6" else "-4"
        rc, out, _ = self.run_cmd(["ip", flag, "-j", "route", "show"], show_in_cli=False)
        if rc == 0 and out.strip():
            try:
                for r in json.loads(out):
                    dst = r.get("dst", "")
                    gw = r.get("gateway", "-")
                    dev = r.get("dev", "-")
                    proto = r.get("protocol", "-")
                    self.route_tree.insert("", "end", values=(dst, gw, dev, proto))
            except json.JSONDecodeError:
                pass

    def _build_route_args(self, action):
        flag = "-6" if self.route_family.get() == "IPv6" else "-4"
        dst = self.route_dst.get().strip()
        gw = self.route_gw.get().strip()
        dev = self.route_dev.get().strip()
        args = ["ip", flag, "route", action, dst]
        if gw and gw != "-":
            args.extend(["via", gw])
        if dev and dev != "-":
            args.extend(["dev", dev])
        return args

    def add_route(self):
        if not self.route_dst.get().strip():
            self._show_message(
                "showwarning",
                "Missing destination",
                "Enter a destination network (for example 10.20.0.0/24 or default).",
            )
            return
        rc, _, _ = self.run_cmd(self._build_route_args("add"))
        if rc == 0:
            self.refresh_routes()

    def del_route(self):
        if not self.route_dst.get().strip():
            return
        rc, _, _ = self.run_cmd(self._build_route_args("del"))
        if rc == 0:
            self.refresh_routes()

    def run_frr_cmd(self):
        raw = self.frr_cmd_entry.get().strip()
        if not raw:
            return
        parts = [p.strip() for p in raw.split(";") if p.strip()]
        args = ["vtysh"]
        for p in parts:
            args.extend(["-c", p])
        self.run_cmd(args)
        self.refresh_routes()

    # -------------------- 3. NAT & Firewall (nftables + conntrack) --------------------

    def _build_nat_tab(self):
        source_nat = ttk.LabelFrame(self.tab_nat, text="Source NAT (SNAT)", padding=8)
        source_nat.pack(fill="x", pady=(0, 8))
        ttk.Label(source_nat, text="WAN interface:").grid(row=0, column=0, padx=4, pady=4)
        self.wan_iface_var = tk.StringVar()
        self.wan_iface = ttk.Combobox(source_nat, width=14, textvariable=self.wan_iface_var)
        self.wan_iface.grid(row=0, column=1, padx=4, pady=4)
        ttk.Button(
            source_nat,
            text="Add masquerade",
            command=self.add_masquerade,
        ).grid(row=0, column=2, padx=4, pady=4)

        destination_nat = ttk.LabelFrame(self.tab_nat, text="Destination NAT (DNAT)", padding=8)
        destination_nat.pack(fill="x")
        ttk.Label(destination_nat, text="Protocol:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.dnat_protocol = ttk.Combobox(
            destination_nat,
            width=10,
            values=("TCP", "UDP"),
            state="readonly",
        )
        self.dnat_protocol.set("TCP")
        self.dnat_protocol.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(destination_nat, text="External port:").grid(
            row=0, column=2, padx=4, pady=4, sticky="w"
        )
        self.dnat_port = ttk.Entry(destination_nat, width=10)
        self.dnat_port.grid(row=0, column=3, padx=4, pady=4)
        self.dnat_port.insert(0, "8080")

        ttk.Label(destination_nat, text="Destination IP:port:").grid(
            row=0, column=4, padx=4, pady=4, sticky="w"
        )
        self.dnat_target = ttk.Entry(destination_nat, width=24)
        self.dnat_target.grid(row=0, column=5, padx=4, pady=4)
        self.dnat_target.insert(0, "10.0.0.10:80")
        ttk.Button(
            destination_nat,
            text="Add DNAT rule",
            command=self.add_port_forward,
        ).grid(row=0, column=6, padx=4, pady=4)

    def _build_firewall_tab(self):
        policy = ttk.LabelFrame(self.tab_firewall, text="Stateful firewall", padding=8)
        policy.pack(fill="x", pady=(0, 8))
        ttk.Label(policy, text="Trusted LAN interface:").grid(
            row=0, column=0, padx=4, pady=4, sticky="w"
        )
        self.firewall_lan_iface = ttk.Combobox(policy, width=14, state="readonly")
        self.firewall_lan_iface.grid(row=0, column=1, padx=4, pady=4)
        ttk.Label(policy, text="WAN interface:").grid(
            row=0, column=2, padx=4, pady=4, sticky="w"
        )
        self.firewall_wan_iface = ttk.Combobox(
            policy,
            width=14,
            textvariable=self.wan_iface_var,
            state="readonly",
        )
        self.firewall_wan_iface.grid(row=0, column=3, padx=4, pady=4)
        ttk.Button(policy, text="Enable firewall", command=self.enable_firewall).grid(
            row=0, column=4, padx=4, pady=4
        )
        ttk.Button(policy, text="Disable firewall", command=self.disable_firewall).grid(
            row=0, column=5, padx=4, pady=4
        )
        ttk.Button(policy, text="Refresh", command=self._refresh_fw_all).grid(
            row=0, column=6, padx=4, pady=4
        )
        self.firewall_status = tk.StringVar(value="Firewall status is unknown.")
        ttk.Label(policy, textvariable=self.firewall_status, wraplength=900).grid(
            row=1, column=0, columnspan=7, sticky="w", padx=4, pady=(4, 0)
        )
        ttk.Label(
            policy,
            text=(
                "Unsolicited inbound traffic is blocked. Replies, essential ICMP, "
                "LAN DNS/DHCP, and new LAN-to-WAN connections are allowed."
            ),
            wraplength=900,
        ).grid(row=2, column=0, columnspan=7, sticky="w", padx=4, pady=(4, 0))

        allow = ttk.LabelFrame(self.tab_firewall, text="Allow rule", padding=8)
        allow.pack(fill="x", pady=(0, 8))
        fields = (
            ("Traffic:", 0),
            ("Protocol:", 1),
            ("Source IP/CIDR (optional):", 2),
            ("Destination IP (optional):", 3),
            ("Destination port (optional):", 4),
        )
        for label, column in fields:
            ttk.Label(allow, text=label).grid(
                row=0, column=column, padx=4, pady=4, sticky="w"
            )
        self.firewall_traffic = ttk.Combobox(
            allow,
            width=18,
            values=("Router input", "DNAT forwarded"),
            state="readonly",
        )
        self.firewall_traffic.set("Router input")
        self.firewall_traffic.grid(row=1, column=0, padx=4, pady=4, sticky="ew")
        self.firewall_protocol = ttk.Combobox(
            allow,
            width=10,
            values=("Any", "TCP", "UDP", "ICMP", "ICMPv6"),
            state="readonly",
        )
        self.firewall_protocol.set("Any")
        self.firewall_protocol.grid(row=1, column=1, padx=4, pady=4, sticky="ew")
        self.firewall_source = ttk.Entry(allow, width=20)
        self.firewall_source.grid(row=1, column=2, padx=4, pady=4, sticky="ew")
        self.firewall_destination = ttk.Entry(allow, width=20)
        self.firewall_destination.grid(row=1, column=3, padx=4, pady=4, sticky="ew")
        self.firewall_destination_port = ttk.Entry(allow, width=12)
        self.firewall_destination_port.grid(row=1, column=4, padx=4, pady=4, sticky="ew")
        ttk.Button(allow, text="Add allow rule", command=self.add_firewall_allow_rule).grid(
            row=1, column=5, padx=4, pady=4
        )
        ttk.Label(
            allow,
            text=(
                "DNAT rules match the translated destination. Specify a source, "
                "protocol, destination address, and/or destination port as needed."
            ),
            wraplength=900,
        ).grid(row=2, column=0, columnspan=6, sticky="w", padx=4, pady=(4, 0))
        for column in range(2, 5):
            allow.columnconfigure(column, weight=1)

        split = ttk.PanedWindow(self.tab_firewall, orient="horizontal")
        split.pack(fill="both", expand=True)
        nft_box = ttk.LabelFrame(split, text="Current nftables ruleset", padding=6)
        split.add(nft_box, weight=1)
        self.nft_text = tk.Text(nft_box, font=("DejaVu Sans Mono", 9), wrap="none")
        self.nft_text.pack(fill="both", expand=True)

        ct_box = ttk.LabelFrame(split, text="Active connections (conntrack -L)", padding=6)
        split.add(ct_box, weight=1)
        self.ct_text = tk.Text(ct_box, font=("DejaVu Sans Mono", 9), wrap="none")
        self.ct_text.pack(fill="both", expand=True)

    def _refresh_fw_all(self):
        interfaces = [name for name in self.get_interface_names() if name != "lo"]
        self.wan_iface["values"] = interfaces
        self.firewall_wan_iface["values"] = interfaces
        self.firewall_lan_iface["values"] = interfaces
        if self.wan_iface.get() not in interfaces:
            self.wan_iface.set(interfaces[0] if interfaces else "")
        if self.firewall_lan_iface.get() not in interfaces:
            self.firewall_lan_iface.set("")
        self.refresh_nft()
        self.refresh_conntrack()
        self._refresh_firewall_status()

    def ensure_nft_table(self):
        rc, _, _ = self.run_cmd(
            ["nft", "list", "table", "inet", NFT_TABLE],
            show_in_cli=False,
        )
        if rc != 0:
            self._run_network_cmd(["nft", "add", "table", "inet", NFT_TABLE])

        chains = {
            "input": "{ type filter hook input priority 0; policy accept; }",
            "forward": "{ type filter hook forward priority 0; policy accept; }",
            "prerouting": "{ type nat hook prerouting priority -100; policy accept; }",
            "postrouting": "{ type nat hook postrouting priority 100; policy accept; }",
        }
        for chain, definition in chains.items():
            rc, _, _ = self.run_cmd(
                ["nft", "list", "chain", "inet", NFT_TABLE, chain],
                show_in_cli=False,
            )
            if rc != 0:
                self._run_network_cmd(
                    ["nft", "add", "chain", "inet", NFT_TABLE, chain, definition]
                )

    def _ensure_firewall_chains(self):
        self.ensure_nft_table()
        managed_chains = (
            "stateful_input",
            "stateful_forward",
            "allow_input",
            "allow_forward",
        )
        for chain in managed_chains:
            rc, _, _ = self.run_cmd(
                ["nft", "list", "chain", "inet", NFT_TABLE, chain],
                show_in_cli=False,
            )
            if rc != 0:
                self._run_network_cmd(
                    ["nft", "add", "chain", "inet", NFT_TABLE, chain]
                )

        for base_chain, managed_chain in (
            ("input", "stateful_input"),
            ("forward", "stateful_forward"),
            ("input", "allow_input"),
            ("forward", "allow_forward"),
        ):
            marker = f"router_settings_jump_{managed_chain}"
            self._add_nft_rule_once(
                base_chain,
                ["jump", managed_chain],
                marker,
            )

    def _add_nft_rule_once(self, chain, expression, marker):
        rc, output, error = self.run_cmd(
            ["nft", "list", "chain", "inet", NFT_TABLE, chain],
            show_in_cli=False,
        )
        if rc != 0:
            raise RuntimeError(error.strip() or f"Could not read nftables chain {chain}.")
        if marker in output:
            return False
        self._run_network_cmd(
            ["nft", "add", "rule", "inet", NFT_TABLE, chain, *expression, "comment", marker]
        )
        return True

    def _set_firewall_policy(self, chain, policy):
        self._run_network_cmd(
            ["nft", "chain", "inet", NFT_TABLE, chain, f"{{ policy {policy}; }}"]
        )

    def _firewall_policies(self):
        policies = {}
        for chain in ("input", "forward"):
            rc, output, _ = self.run_cmd(
                ["nft", "list", "chain", "inet", NFT_TABLE, chain],
                show_in_cli=False,
            )
            if rc != 0:
                return None
            policies[chain] = "policy drop" in output
        return policies

    def _refresh_firewall_status(self):
        policies = self._firewall_policies()
        if policies is None:
            self.firewall_status.set("Firewall table is not initialized.")
            return
        if all(policies.values()):
            self.firewall_status.set("Firewall is enabled (default-deny input and forwarding).")
        elif any(policies.values()):
            self.firewall_status.set("Firewall is partially enabled. Review the nftables ruleset.")
        else:
            self.firewall_status.set("Firewall is disabled.")

    @staticmethod
    def _build_firewall_rule(traffic, protocol, source, destination, destination_port):
        if traffic not in ("Router input", "DNAT forwarded"):
            raise ValueError("Select Router input or DNAT forwarded traffic.")
        if protocol not in ("Any", "TCP", "UDP", "ICMP", "ICMPv6"):
            raise ValueError("Select a supported protocol.")

        source_network = ipaddress.ip_network(source, strict=False) if source else None
        destination_address = ipaddress.ip_address(destination) if destination else None
        address_versions = {
            value.version for value in (source_network, destination_address) if value
        }
        if len(address_versions) > 1:
            raise ValueError("Source and destination addresses must use the same IP version.")

        port = None
        if destination_port:
            if protocol not in ("TCP", "UDP"):
                raise ValueError("Choose TCP or UDP when specifying a destination port.")
            if not destination_port.isdecimal():
                raise ValueError("Destination port must be a number from 1 to 65535.")
            port = int(destination_port)
            if not 1 <= port <= 65535:
                raise ValueError("Destination port must be between 1 and 65535.")

        address_version = next(iter(address_versions), None)
        if protocol == "ICMP" and address_version == 6:
            raise ValueError("ICMP does not match an IPv6 address.")
        if protocol == "ICMPv6" and address_version == 4:
            raise ValueError("ICMPv6 does not match an IPv4 address.")

        chain = "input" if traffic == "Router input" else "forward"
        expression = []
        if traffic == "DNAT forwarded":
            expression.extend(["ct", "status", "dnat"])
        if source_network:
            family = "ip" if source_network.version == 4 else "ip6"
            expression.extend([family, "saddr", str(source_network)])
        if destination_address:
            family = "ip" if destination_address.version == 4 else "ip6"
            expression.extend([family, "daddr", str(destination_address)])
        if protocol in ("TCP", "UDP"):
            expression.append(protocol.lower())
            if port is not None:
                expression.extend(["dport", str(port)])
        elif protocol == "ICMP":
            expression.append("icmp")
        elif protocol == "ICMPv6":
            expression.append("icmpv6")
        expression.append("accept")
        return chain, expression

    def add_masquerade(self):
        wan = self.wan_iface.get().strip()
        if not wan:
            self._show_message("showwarning", "Missing WAN interface", "Select an outgoing WAN interface.")
            return
        try:
            self.ensure_nft_table()
            self._run_network_cmd(
                ["nft", "add", "rule", "inet", NFT_TABLE, "postrouting", "oifname", wan, "masquerade"]
            )
            self.refresh_nft()
        except RuntimeError as exc:
            self._show_message("showerror", "Could not add masquerade rule", str(exc))

    def add_port_forward(self):
        external_port = self.dnat_port.get().strip()
        target = self.dnat_target.get().strip()
        try:
            external_port = int(external_port)
            if not 1 <= external_port <= 65535:
                raise ValueError
            match = re.fullmatch(r"(?:\[([^\]]+)\]|([^:]+)):(\d+)", target)
            if not match:
                raise ValueError
            host = match.group(1) or match.group(2)
            target_port = int(match.group(3))
            address = ipaddress.ip_address(host)
            if not 1 <= target_port <= 65535:
                raise ValueError
            target = f"[{address}]:{target_port}" if address.version == 6 else f"{address}:{target_port}"
        except ValueError:
            self._show_message(
                "showwarning",
                "Invalid DNAT values",
                "Enter ports from 1 to 65535 and a destination in IP:port format "
                "(use [IPv6]:port for IPv6).",
            )
            return
        try:
            self.ensure_nft_table()
            self._run_network_cmd([
                "nft", "add", "rule", "inet", NFT_TABLE, "prerouting",
                self.dnat_protocol.get().lower(), "dport", str(external_port), "dnat", "to", target,
            ])
            self.refresh_nft()
        except RuntimeError as exc:
            self._show_message("showerror", "Could not add DNAT rule", str(exc))

    def enable_firewall(self):
        policies = self._firewall_policies()
        if policies and all(policies.values()):
            self.firewall_status.set("Firewall is already enabled. Disable it before changing interfaces.")
            return
        if policies and any(policies.values()):
            self._show_message(
                "showerror",
                "Firewall is partially enabled",
                "Disable the firewall before enabling it again.",
            )
            return

        lan = self.firewall_lan_iface.get().strip()
        wan = self.firewall_wan_iface.get().strip()
        interfaces = self.get_interface_names()
        if lan not in interfaces or wan not in interfaces:
            self._show_message(
                "showwarning",
                "Missing interface",
                "Select both a trusted LAN interface and a WAN interface.",
            )
            return
        if lan == wan:
            self._show_message(
                "showwarning",
                "Invalid interface selection",
                "The trusted LAN and WAN interfaces must be different.",
            )
            return

        try:
            self._ensure_firewall_chains()
            for chain in ("stateful_input", "stateful_forward"):
                self._run_network_cmd(["nft", "flush", "chain", "inet", NFT_TABLE, chain])

            input_rules = (
                ["iifname", "lo", "accept"],
                ["ct", "state", "established,related", "accept"],
                [
                    "icmp", "type",
                    "{ destination-unreachable, time-exceeded, parameter-problem, echo-request }",
                    "accept",
                ],
                [
                    "icmpv6", "type",
                    "{ destination-unreachable, packet-too-big, time-exceeded, parameter-problem, "
                    "nd-neighbor-solicit, nd-neighbor-advert, nd-router-solicit, nd-router-advert }",
                    "accept",
                ],
                ["iifname", lan, "udp", "dport", "53", "accept"],
                ["iifname", lan, "tcp", "dport", "53", "accept"],
                ["iifname", lan, "udp", "dport", "67", "accept"],
            )
            forward_rules = (
                ["ct", "state", "established,related", "accept"],
                [
                    "iifname", lan, "oifname", wan,
                    "ct", "state", "new,established,related", "accept",
                ],
            )
            for rule in input_rules:
                self._run_network_cmd(
                    ["nft", "add", "rule", "inet", NFT_TABLE, "stateful_input", *rule]
                )
            for rule in forward_rules:
                self._run_network_cmd(
                    ["nft", "add", "rule", "inet", NFT_TABLE, "stateful_forward", *rule]
                )

            self._set_firewall_policy("forward", "drop")
            try:
                self._set_firewall_policy("input", "drop")
            except RuntimeError:
                self._set_firewall_policy("forward", "accept")
                raise
            self.firewall_status.set(
                f"Firewall enabled. New connections are allowed from {lan} to {wan}."
            )
            self.refresh_nft()
        except RuntimeError as exc:
            self._refresh_firewall_status()
            self._show_message("showerror", "Could not enable firewall", str(exc))

    def disable_firewall(self):
        try:
            self.ensure_nft_table()
            self._set_firewall_policy("input", "accept")
            self._set_firewall_policy("forward", "accept")
            self.firewall_status.set("Firewall disabled. Input and forwarding policies are ACCEPT.")
            self.refresh_nft()
        except RuntimeError as exc:
            self._refresh_firewall_status()
            self._show_message("showerror", "Could not disable firewall", str(exc))

    def add_firewall_allow_rule(self):
        try:
            chain, expression = self._build_firewall_rule(
                self.firewall_traffic.get(),
                self.firewall_protocol.get(),
                self.firewall_source.get().strip(),
                self.firewall_destination.get().strip(),
                self.firewall_destination_port.get().strip(),
            )
            self._ensure_firewall_chains()
            signature = hashlib.sha256(
                " ".join([chain, *expression]).encode("utf-8")
            ).hexdigest()[:16]
            added = self._add_nft_rule_once(
                "allow_" + chain,
                expression,
                f"router_settings_allow_{signature}",
            )
            self.firewall_status.set(
                "Allow rule added." if added else "This allow rule already exists."
            )
            self.refresh_nft()
        except (RuntimeError, ValueError) as exc:
            self._show_message("showerror", "Invalid firewall rule", str(exc))

    def refresh_nft(self):
        rc, out, _ = self.run_cmd(["nft", "list", "ruleset"], show_in_cli=False)
        self.nft_text.delete("1.0", "end")
        self.nft_text.insert(
            "1.0",
            out if rc == 0 else "Could not load the nftables ruleset.",
        )

    def refresh_conntrack(self):
        rc, out, _ = self.run_cmd(["conntrack", "-L"], show_in_cli=False)
        self.ct_text.delete("1.0", "end")
        if rc == 0:
            self.ct_text.insert("1.0", out if out.strip() else "No active connections.")
        else:
            self.ct_text.insert("1.0", "conntrack is unavailable or permission was denied.")

    # -------------------- 4. DHCP & DNS (dnsmasq) --------------------

    def _build_dhcp_dns_tab(self):
        form = ttk.LabelFrame(
            self.tab_dhcp_dns,
            text="DHCP server and DNS configuration (dnsmasq)",
            padding=8,
        )
        form.pack(fill="x", pady=(0, 8))

        ttk.Label(form, text="Interface:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.dhcp_iface = ttk.Combobox(form, width=10)
        self.dhcp_iface.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(form, text="DHCP start:").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.dhcp_start = ttk.Entry(form, width=15)
        self.dhcp_start.grid(row=0, column=3, padx=4, pady=4)
        self.dhcp_start.insert(0, "10.0.0.100")

        ttk.Label(form, text="DHCP end:").grid(row=0, column=4, padx=4, pady=4, sticky="w")
        self.dhcp_end = ttk.Entry(form, width=15)
        self.dhcp_end.grid(row=0, column=5, padx=4, pady=4)
        self.dhcp_end.insert(0, "10.0.0.200")

        ttk.Label(form, text="Lease:").grid(row=0, column=6, padx=4, pady=4, sticky="w")
        self.dhcp_lease = ttk.Entry(form, width=8)
        self.dhcp_lease.grid(row=0, column=7, padx=4, pady=4)
        self.dhcp_lease.insert(0, "12h")

        ttk.Label(form, text="Upstream DNS:").grid(row=1, column=0, padx=4, pady=4, sticky="w")
        self.dns_upstream = ttk.Entry(form, width=18)
        self.dns_upstream.grid(row=1, column=1, columnspan=2, padx=4, pady=4, sticky="w")
        self.dns_upstream.insert(0, "1.1.1.1")

        ttk.Label(form, text="DHCP DNS IP (optional):").grid(row=1, column=3, padx=4, pady=4, sticky="w")
        self.dhcp_dns_opt = ttk.Entry(form, width=15)
        self.dhcp_dns_opt.grid(row=1, column=4, padx=4, pady=4)
        self.dhcp_dns_opt.insert(0, "")

        ttk.Button(form, text="Generate and apply dnsmasq", command=self.apply_dnsmasq).grid(
            row=1, column=5, columnspan=3, padx=4, pady=4
        )

        # Enter a local record (host=ip) or forward a domain to another DNS server (domain@dns_ip).
        ttk.Label(form, text="Local DNS (host=ip or domain@dns_ip):").grid(
            row=2, column=0, columnspan=3, padx=4, pady=4, sticky="w"
        )
        self.dns_local_rec = ttk.Entry(form, width=36)
        self.dns_local_rec.grid(row=2, column=3, columnspan=3, padx=4, pady=4, sticky="w")
        self.dns_local_rec.insert(0, "router.lab=10.0.0.1")

        prev_frame = ttk.LabelFrame(self.tab_dhcp_dns, text=f"Preview {DNSMASQ_CONF}", padding=6)
        prev_frame.pack(fill="both", expand=True)
        self.dnsmasq_text = tk.Text(prev_frame, font=("DejaVu Sans Mono", 9), wrap="none")
        self.dnsmasq_text.pack(fill="both", expand=True)

    def _build_dnsmasq_content(self):
        iface = self.dhcp_iface.get().strip() or "eth1"
        start = self.dhcp_start.get().strip()
        end = self.dhcp_end.get().strip()
        lease = self.dhcp_lease.get().strip() or "12h"
        upstream = self.dns_upstream.get().strip()
        dhcp_dns = self.dhcp_dns_opt.get().strip()
        local_rec = self.dns_local_rec.get().strip()

        lines = [
            "# Generated by Router Settings",
            f"interface={iface}",
            "bind-interfaces",
            "domain-needed",
            "bogus-priv",
        ]
        if start and end:
            lines.append(f"dhcp-range={start},{end},{lease}")
        if dhcp_dns:
            lines.append(f"dhcp-option=option:dns-server,{dhcp_dns}")
        if upstream:
            lines.append("no-resolv")
            lines.append(f"server={upstream}")

        if local_rec:
            if "@" in local_rec:
                # Forward this domain to a DNS server outside the router.
                domain, dns_srv = local_rec.split("@", 1)
                lines.append(f"server=/{domain.strip()}/{dns_srv.strip()}")
            elif "=" in local_rec:
                # Create a local A (IPv4) or AAAA (IPv6) record on the router.
                host, ip = local_rec.split("=", 1)
                lines.append(f"address=/{host.strip()}/{ip.strip()}")

        return "\n".join(lines) + "\n"

    def load_dnsmasq_preview(self):
        self.dhcp_iface["values"] = self.get_interface_names()
        self.dnsmasq_text.delete("1.0", "end")
        if os.path.exists(DNSMASQ_CONF):
            with open(DNSMASQ_CONF, "r", encoding="utf-8") as f:
                self.dnsmasq_text.insert("1.0", f.read())
        else:
            self.dnsmasq_text.insert("1.0", self._build_dnsmasq_content())

    def apply_dnsmasq(self):
        content = self._build_dnsmasq_content()
        os.makedirs(os.path.dirname(DNSMASQ_CONF), exist_ok=True)
        with open(DNSMASQ_CONF, "w", encoding="utf-8") as f:
            f.write(content)
        self.log_cli(f"[WRITE] {DNSMASQ_CONF}")
        self.load_dnsmasq_preview()

        if shutil.which("service"):
            self.run_cmd(["service", "dnsmasq", "restart"])
        elif shutil.which("pkill"):
            self.run_cmd(["pkill", "-x", "dnsmasq"])
            self.run_cmd(["dnsmasq"])

    # -------------------- Configuration export --------------------

    def save_snapshot(self):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        rc, out, _ = self.run_cmd(["nft", "list", "ruleset"])
        if rc == 0:
            with open(os.path.join(BACKUP_DIR, "ruleset.nft"), "w", encoding="utf-8") as f:
                f.write(out)

        if os.path.exists(DNSMASQ_CONF):
            shutil.copy2(DNSMASQ_CONF, os.path.join(BACKUP_DIR, "dnsmasq.conf"))

        if shutil.which("vtysh"):
            rc_frr, out_frr, _ = self.run_cmd(["vtysh", "-c", "show running-config"])
            if rc_frr == 0 and out_frr.strip():
                frr_path = os.path.join(BACKUP_DIR, "frr.conf")
                with open(frr_path, "w", encoding="utf-8") as f:
                    f.write(out_frr)
                self.log_cli(f"[WRITE] {frr_path}")

        self._show_message(
            "showinfo",
            "Saved",
            f"Configuration saved to {BACKUP_DIR}",
        )


if __name__ == "__main__":
    if not os.environ.get("DISPLAY"):
        os.environ["DISPLAY"] = ":0"
    try:
        app = RouterSettingsApp()
    except tk.TclError as exc:
        raise SystemExit(
            f"Could not open the GUI (DISPLAY={os.environ.get('DISPLAY')}): {exc}\n"
            "Run the application in a graphical/VNC session or from the JWM menu."
        ) from exc
    app.mainloop()
