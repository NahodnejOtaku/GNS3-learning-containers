#!/usr/bin/env python3
import json
import os
import shutil
import subprocess
import tkinter as tk
from tkinter import messagebox, ttk

BACKUP_DIR = "/root/router-config"
DNSMASQ_CONF = "/etc/dnsmasq.d/lab-winbox.conf"
FRR_DAEMONS_FILE = "/etc/frr/daemons"
NFT_TABLE = "lab_winbox"


class LabWinboxApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Lab WinBox — Výukový router")
        self.geometry("1080x740")
        self.minsize(900, 600)

        self._build_layout()
        self.refresh_all_combos()
        self.refresh_interfaces()
        self.refresh_routes()
        self.refresh_nft()
        self.refresh_conntrack()
        self.load_dnsmasq_preview()

    # -------------------- Společné pomocné metody --------------------

    def run_cmd(self, args, dry_run=False, show_in_cli=True):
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
                timeout=15,
            )
            if show_in_cli:
                if proc.stdout.strip():
                    self.log_cli(proc.stdout.strip())
                if proc.returncode != 0 and proc.stderr.strip():
                    self.log_cli(f"ERR ({proc.returncode}): {proc.stderr.strip()}")
            return proc.returncode, proc.stdout, proc.stderr
        except FileNotFoundError:
            msg = f"Příkaz nenalezen: {args[0]}"
            if show_in_cli:
                self.log_cli(f"ERR: {msg}")
            return 127, "", msg
        except Exception as exc:
            if show_in_cli:
                self.log_cli(f"ERR: {exc}")
            return 1, "", str(exc)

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

    # -------------------- Hlavní layout --------------------

    def _build_layout(self):
        top_bar = ttk.Frame(self, padding=(8, 6))
        top_bar.pack(fill="x")

        ttk.Label(
            top_bar,
            text="LAB WINBOX",
            font=("TkDefaultFont", 12, "bold"),
        ).pack(side="left")

        ttk.Label(
            top_bar,
            text="  |  IPv4/IPv6 · iproute2 · nftables · FRR · dnsmasq · conntrack",
            foreground="#555555",
        ).pack(side="left")

        ttk.Button(
            top_bar,
            text="Uložit konfiguraci (/root/router-config)",
            command=self.save_snapshot,
        ).pack(side="right")

        main_paned = ttk.PanedWindow(self, orient="vertical")
        main_paned.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.notebook = ttk.Notebook(main_paned)
        main_paned.add(self.notebook, weight=3)

        cli_frame = ttk.LabelFrame(main_paned, text="Live CLI / Výstup příkazů", padding=6)
        main_paned.add(cli_frame, weight=1)

        cli_ctrl = ttk.Frame(cli_frame)
        cli_ctrl.pack(fill="x", pady=(0, 4))
        ttk.Button(cli_ctrl, text="Vyčistit konzoli", command=self.clear_cli).pack(side="right")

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
        self.tab_nat_fw = ttk.Frame(self.notebook, padding=8)
        self.tab_dhcp_dns = ttk.Frame(self.notebook, padding=8)

        self.notebook.add(self.tab_ifaces, text="Interfaces & IP")
        self.notebook.add(self.tab_routing, text="Routing (Static & FRR)")
        self.notebook.add(self.tab_nat_fw, text="NAT & Firewall")
        self.notebook.add(self.tab_dhcp_dns, text="DHCP & DNS (dnsmasq)")

        self._build_interfaces_tab()
        self._build_routing_tab()
        self._build_nat_fw_tab()
        self._build_dhcp_dns_tab()

    # -------------------- 1. Interfaces & IP --------------------

    def _build_interfaces_tab(self):
        ctrl = ttk.LabelFrame(self.tab_ifaces, text="Správa IPv4/IPv6 adresy a stavu rozhraní", padding=8)
        ctrl.pack(fill="x", pady=(0, 8))

        ttk.Label(ctrl, text="Rozhraní:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.iface_combo = ttk.Combobox(ctrl, width=14)
        self.iface_combo.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(ctrl, text="IP/CIDR (IPv4 nebo IPv6):").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.ip_entry = ttk.Entry(ctrl, width=26)
        self.ip_entry.grid(row=0, column=3, padx=4, pady=4)
        self.ip_entry.insert(0, "10.0.0.1/24")

        ttk.Button(ctrl, text="+ Přidat IP", command=self.add_ip).grid(row=0, column=4, padx=4, pady=4)
        ttk.Button(ctrl, text="- Odebrat IP", command=self.del_ip).grid(row=0, column=5, padx=4, pady=4)
        ttk.Button(ctrl, text="Link UP", command=lambda: self.set_link("up")).grid(row=0, column=6, padx=4, pady=4)
        ttk.Button(ctrl, text="Link DOWN", command=lambda: self.set_link("down")).grid(row=0, column=7, padx=4, pady=4)
        ttk.Button(ctrl, text="Obnovit", command=self.refresh_interfaces).grid(row=0, column=8, padx=4, pady=4)

        cols = ("iface", "state", "mac", "addresses")
        self.iface_tree = ttk.Treeview(self.tab_ifaces, columns=cols, show="headings", height=12)
        self.iface_tree.heading("iface", text="Rozhraní")
        self.iface_tree.heading("state", text="Stav")
        self.iface_tree.heading("mac", text="MAC")
        self.iface_tree.heading("addresses", text="IPv4 / IPv6 adresy")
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

    def add_ip(self):
        iface = self.iface_combo.get().strip()
        cidr = self.ip_entry.get().strip()
        if not iface or not cidr:
            messagebox.showwarning("Chybí údaje", "Vyberte rozhraní a zadejte IP/CIDR.")
            return
        rc, _, _ = self.run_cmd(["ip", "addr", "add", cidr, "dev", iface])
        if rc == 0:
            self.refresh_interfaces()

    def del_ip(self):
        iface = self.iface_combo.get().strip()
        cidr = self.ip_entry.get().strip()
        if not iface or not cidr:
            messagebox.showwarning("Chybí údaje", "Vyberte rozhraní a zadejte IP/CIDR.")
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

    # -------------------- 2. Routing (Static & FRR) --------------------

    def _build_routing_tab(self):
        stat_frame = ttk.LabelFrame(self.tab_routing, text="Statické routování (jádro Linuxu)", padding=8)
        stat_frame.pack(fill="x", pady=(0, 8))

        ttk.Label(stat_frame, text="Rodina:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.route_family = ttk.Combobox(stat_frame, width=8, values=["IPv4", "IPv6"], state="readonly")
        self.route_family.grid(row=0, column=1, padx=4, pady=4)
        self.route_family.set("IPv4")
        self.route_family.bind("<<ComboboxSelected>>", lambda _e: self.refresh_routes())

        ttk.Label(stat_frame, text="Cíl (CIDR / default):").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.route_dst = ttk.Entry(stat_frame, width=20)
        self.route_dst.grid(row=0, column=3, padx=4, pady=4)
        self.route_dst.insert(0, "10.20.0.0/24")

        ttk.Label(stat_frame, text="Next-hop (GW):").grid(row=0, column=4, padx=4, pady=4, sticky="w")
        self.route_gw = ttk.Entry(stat_frame, width=18)
        self.route_gw.grid(row=0, column=5, padx=4, pady=4)

        ttk.Label(stat_frame, text="Rozhraní (vol.):").grid(row=0, column=6, padx=4, pady=4, sticky="w")
        self.route_dev = ttk.Combobox(stat_frame, width=10)
        self.route_dev.grid(row=0, column=7, padx=4, pady=4)

        btn_row = ttk.Frame(stat_frame)
        btn_row.grid(row=1, column=0, columnspan=8, sticky="w", pady=(4, 0))
        ttk.Button(btn_row, text="+ Přidat routu", command=self.add_route).pack(side="left", padx=2)
        ttk.Button(btn_row, text="- Smazat routu", command=self.del_route).pack(side="left", padx=2)
        ttk.Button(btn_row, text="Obnovit tabulku", command=self.refresh_routes).pack(side="left", padx=2)

        cols = ("dst", "gw", "dev", "protocol")
        self.route_tree = ttk.Treeview(self.tab_routing, columns=cols, show="headings", height=7)
        self.route_tree.heading("dst", text="Cílová síť")
        self.route_tree.heading("gw", text="Gateway")
        self.route_tree.heading("dev", text="Rozhraní")
        self.route_tree.heading("protocol", text="Zdroj / Protokol")
        self.route_tree.column("dst", width=240)
        self.route_tree.column("gw", width=200)
        self.route_tree.column("dev", width=110)
        self.route_tree.column("protocol", width=180)
        self.route_tree.pack(fill="both", expand=True, pady=(0, 8))
        self.route_tree.bind("<<TreeviewSelect>>", self._on_route_select)

        frr_frame = ttk.LabelFrame(self.tab_routing, text="Dynamické routování — FRR (vtysh)", padding=8)
        frr_frame.pack(fill="x")

        ttk.Label(frr_frame, text="FRR příkaz:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.frr_cmd_entry = ttk.Entry(frr_frame, width=54)
        self.frr_cmd_entry.grid(row=0, column=1, padx=4, pady=4)
        self.frr_cmd_entry.insert(0, "show ip ospf neighbor")

        ttk.Button(frr_frame, text="Spustit vtysh", command=self.run_frr_cmd).grid(row=0, column=2, padx=4, pady=4)
        ttk.Button(frr_frame, text="Spustit / povolit FRR démony", command=self.start_frr_daemons).grid(
            row=0, column=3, padx=4, pady=4
        )

        tmpl_frame = ttk.Frame(frr_frame)
        tmpl_frame.grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Label(tmpl_frame, text="Šablony:").pack(side="left", padx=(0, 6))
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
            self.log_cli("ERR: Nenalezen skript pro spuštění FRR.")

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
            messagebox.showwarning("Chybí cíl", "Zadejte cílovou síť (např. 10.20.0.0/24 nebo default).")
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

    def _build_nat_fw_tab(self):
        top = ttk.LabelFrame(self.tab_nat_fw, text="Rychlá pravidla NAT (IPv4) a Firewallu (IPv4/IPv6 nftables)", padding=8)
        top.pack(fill="x", pady=(0, 8))

        ttk.Button(
            top,
            text="Inicializovat tabulku lab_winbox",
            command=self.ensure_nft_table,
        ).grid(row=0, column=0, padx=4, pady=4)

        ttk.Label(top, text="WAN rozhraní:").grid(row=0, column=1, padx=4, pady=4)
        self.wan_iface = ttk.Combobox(top, width=10)
        self.wan_iface.grid(row=0, column=2, padx=4, pady=4)
        ttk.Button(top, text="+ Masquerade (SNAT)", command=self.add_masquerade).grid(row=0, column=3, padx=4, pady=4)

        ttk.Label(top, text="TCP port:").grid(row=1, column=0, padx=4, pady=4, sticky="w")
        self.dnat_port = ttk.Entry(top, width=8)
        self.dnat_port.grid(row=1, column=1, padx=4, pady=4)
        self.dnat_port.insert(0, "8080")

        ttk.Label(top, text="Cíl (IP:PORT):").grid(row=1, column=2, padx=4, pady=4, sticky="w")
        self.dnat_target = ttk.Entry(top, width=20)
        self.dnat_target.grid(row=1, column=3, padx=4, pady=4)
        self.dnat_target.insert(0, "10.0.0.10:80")

        ttk.Button(top, text="+ Port Forward (DNAT)", command=self.add_port_forward).grid(row=1, column=4, padx=4, pady=4)

        ttk.Label(top, text="DROP zdroj IP (v4/v6):").grid(row=2, column=0, padx=4, pady=4, sticky="w")
        self.drop_ip_entry = ttk.Entry(top, width=22)
        self.drop_ip_entry.grid(row=2, column=1, columnspan=2, padx=4, pady=4, sticky="w")
        ttk.Button(top, text="+ Drop IP (input/forward)", command=self.add_drop_ip).grid(row=2, column=3, padx=4, pady=4)
        ttk.Button(top, text="Obnovit ruleset & conntrack", command=self._refresh_fw_all).grid(row=2, column=4, padx=4, pady=4)

        split = ttk.PanedWindow(self.tab_nat_fw, orient="horizontal")
        split.pack(fill="both", expand=True)

        nft_box = ttk.LabelFrame(split, text="Aktuální nftables ruleset", padding=6)
        split.add(nft_box, weight=1)
        self.nft_text = tk.Text(nft_box, font=("DejaVu Sans Mono", 9), wrap="none")
        self.nft_text.pack(fill="both", expand=True)

        ct_box = ttk.LabelFrame(split, text="Aktivní spojení (conntrack -L)", padding=6)
        split.add(ct_box, weight=1)
        self.ct_text = tk.Text(ct_box, font=("DejaVu Sans Mono", 9), wrap="none")
        self.ct_text.pack(fill="both", expand=True)

    def _refresh_fw_all(self):
        self.wan_iface["values"] = self.get_interface_names()
        self.refresh_nft()
        self.refresh_conntrack()

    def ensure_nft_table(self):
        cmds = [
            ["nft", "add", "table", "inet", NFT_TABLE],
            ["nft", "add", "chain", "inet", NFT_TABLE, "input", "{ type filter hook input priority 0 ; policy accept ; }"],
            ["nft", "add", "chain", "inet", NFT_TABLE, "forward", "{ type filter hook forward priority 0 ; policy accept ; }"],
            ["nft", "add", "chain", "inet", NFT_TABLE, "prerouting", "{ type nat hook prerouting priority -100 ; policy accept ; }"],
            ["nft", "add", "chain", "inet", NFT_TABLE, "postrouting", "{ type nat hook postrouting priority 100 ; policy accept ; }"],
        ]
        for c in cmds:
            self.run_cmd(c)
        self.refresh_nft()

    def add_masquerade(self):
        wan = self.wan_iface.get().strip()
        if not wan:
            messagebox.showwarning("Chybí WAN", "Vyberte odchozí WAN rozhraní.")
            return
        self.ensure_nft_table()
        self.run_cmd([
            "nft", "add", "rule", "inet", NFT_TABLE, "postrouting",
            "oifname", wan, "masquerade",
        ])
        self.refresh_nft()

    def add_port_forward(self):
        port = self.dnat_port.get().strip()
        target = self.dnat_target.get().strip()
        if not port or ":" not in target:
            messagebox.showwarning("Chybné údaje", "Zadejte TCP port a cíl ve tvaru IP:PORT.")
            return
        self.ensure_nft_table()
        self.run_cmd([
            "nft", "add", "rule", "inet", NFT_TABLE, "prerouting",
            "tcp", "dport", port, "dnat", "to", target,
        ])
        self.refresh_nft()

    def add_drop_ip(self):
        src = self.drop_ip_entry.get().strip()
        if not src:
            messagebox.showwarning("Chybí IP", "Zadejte zdrojovou IPv4 nebo IPv6 adresu.")
            return
        self.ensure_nft_table()
        proto = "ip6" if ":" in src else "ip"
        self.run_cmd(["nft", "add", "rule", "inet", NFT_TABLE, "input", proto, "saddr", src, "drop"])
        self.run_cmd(["nft", "add", "rule", "inet", NFT_TABLE, "forward", proto, "saddr", src, "drop"])
        self.refresh_nft()

    def refresh_nft(self):
        rc, out, _ = self.run_cmd(["nft", "list", "ruleset"], show_in_cli=False)
        self.nft_text.delete("1.0", "end")
        self.nft_text.insert("1.0", out if rc == 0 else "Nepodařilo se načíst nftables ruleset.")

    def refresh_conntrack(self):
        rc, out, _ = self.run_cmd(["conntrack", "-L"], show_in_cli=False)
        self.ct_text.delete("1.0", "end")
        if rc == 0:
            self.ct_text.insert("1.0", out if out.strip() else "(žádná aktivní spojení)")
        else:
            self.ct_text.insert("1.0", "conntrack není dostupný nebo nemá oprávnění.")

    # -------------------- 4. DHCP & DNS (dnsmasq) --------------------

    def _build_dhcp_dns_tab(self):
        form = ttk.LabelFrame(self.tab_dhcp_dns, text="Konfigurace DHCP serveru a DNS (dnsmasq)", padding=8)
        form.pack(fill="x", pady=(0, 8))

        ttk.Label(form, text="Rozhraní:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.dhcp_iface = ttk.Combobox(form, width=10)
        self.dhcp_iface.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(form, text="DHCP od:").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.dhcp_start = ttk.Entry(form, width=15)
        self.dhcp_start.grid(row=0, column=3, padx=4, pady=4)
        self.dhcp_start.insert(0, "10.0.0.100")

        ttk.Label(form, text="DHCP do:").grid(row=0, column=4, padx=4, pady=4, sticky="w")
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

        ttk.Label(form, text="DHCP DNS IP (vol.):").grid(row=1, column=3, padx=4, pady=4, sticky="w")
        self.dhcp_dns_opt = ttk.Entry(form, width=15)
        self.dhcp_dns_opt.grid(row=1, column=4, padx=4, pady=4)
        self.dhcp_dns_opt.insert(0, "")

        ttk.Button(form, text="Generovat & aplikovat dnsmasq", command=self.apply_dnsmasq).grid(
            row=1, column=5, columnspan=3, padx=4, pady=4
        )

        # Lokální záznam na routeru NEBO přesměrování domény na externí DNS server
        ttk.Label(form, text="Lokální DNS (host=ip nebo domena@dns_ip):").grid(
            row=2, column=0, columnspan=3, padx=4, pady=4, sticky="w"
        )
        self.dns_local_rec = ttk.Entry(form, width=36)
        self.dns_local_rec.grid(row=2, column=3, columnspan=3, padx=4, pady=4, sticky="w")
        self.dns_local_rec.insert(0, "router.lab=10.0.0.1")

        prev_frame = ttk.LabelFrame(self.tab_dhcp_dns, text=f"Náhled {DNSMASQ_CONF}", padding=6)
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
            "# Vygenerováno aplikací Lab WinBox",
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
                # Doména řešená jiným (lokálním/interním) DNS serverem mimo router
                domain, dns_srv = local_rec.split("@", 1)
                lines.append(f"server=/{domain.strip()}/{dns_srv.strip()}")
            elif "=" in local_rec:
                # Přímý lokální záznam na routeru (IPv4 -> A, IPv6 -> AAAA)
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

    # -------------------- Export konfigurace --------------------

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

        messagebox.showinfo("Uloženo", f"Konfigurace uložena do {BACKUP_DIR}")


if __name__ == "__main__":
    if not os.environ.get("DISPLAY"):
        os.environ["DISPLAY"] = ":0"
    try:
        app = LabWinboxApp()
    except tk.TclError as exc:
        raise SystemExit(
            f"Nelze otevřít GUI (DISPLAY={os.environ.get('DISPLAY')}): {exc}\n"
            "Spusťte aplikaci v grafickém/VNC sezení nebo z JWM menu."
        ) from exc
    app.mainloop()
