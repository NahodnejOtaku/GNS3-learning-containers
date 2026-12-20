#!/usr/bin/env python3
"""GNS3 Webterm network settings: independent IPv4 and IPv6 controls with persistence."""
import argparse
import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk

CONFIG_DIR = '/root/.config/webterm-network'
CONFIG_FILE = os.path.join(CONFIG_DIR, 'config.json')
LEASE_DIR = '/run/webterm-network'


def solicit_ipv6_router(dev):
    """Request a Router Advertisement using Scapy."""
    from scapy.all import Ether, ICMPv6ND_RS, IPv6, sendp

    packet = (
        Ether(dst="33:33:00:00:00:02") /
        IPv6(dst="ff02::2", hlim=255) /
        ICMPv6ND_RS()
    )

    sendp(packet, iface=dev, verbose=False)


def run(*args, check=True, timeout=8):
    return subprocess.run(args, text=True, capture_output=True, check=check, timeout=timeout)


def ip_json(*args):
    return json.loads(run('ip', '-j', *args).stdout)


def interfaces():
    return sorted(
        (x['ifname'] for x in ip_json('link', 'show') if x['ifname'] != 'lo'),
        key=lambda n: (n != 'eth0', n),
    )


def addresses(dev, family):
    rows = ip_json('-4' if family == 4 else '-6', 'addr', 'show', 'dev', dev)
    return [
        a for row in rows
        for a in row.get('addr_info', [])
        if a.get('family') == ('inet' if family == 4 else 'inet6')
    ]


def gateway(dev, family):
    for route in ip_json('-4' if family == 4 else '-6', 'route', 'show', 'default'):
        if route.get('dev') == dev:
            return route.get('gateway', '')
    return ''


def dns_servers():
    try:
        with open('/etc/resolv.conf', encoding='utf-8') as f:
            return [
                x.split()[1]
                for x in f
                if x.strip().startswith('nameserver ') and len(x.split()) > 1
            ]
    except OSError:
        return []


def parse_dns(value, family):
    values = [x for x in re.split(r'[,;\s]+', value.strip()) if x]
    for item in values:
        if ipaddress.ip_address(item).version != family:
            raise ValueError(f'DNS {item} is not an IPv{family} address')
    return values


def set_family_dns(family, new_servers):
    # Preserve other IP family's nameservers when applying this tab.
    others = []
    for server in dns_servers():
        try:
            if ipaddress.ip_address(server).version != family:
                others.append(server)
        except ValueError:
            pass
    os.makedirs(os.path.dirname('/etc/resolv.conf'), exist_ok=True)
    with open('/etc/resolv.conf', 'w', encoding='utf-8') as f:
        for server in others + new_servers:
            f.write(f'nameserver {server}\n')


def dhclient_pids(dev, family):
    found = []
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            with open(f'/proc/{name}/cmdline', 'rb') as f:
                argv = [v.decode(errors='replace') for v in f.read().split(b'\0') if v]
            if not argv or os.path.basename(argv[0]) != 'dhclient' or dev not in argv[1:]:
                continue
            if ('-6' in argv) == (family == 6):
                found.append(int(name))
        except (OSError, ValueError):
            pass
    return found


def stop_dhcp(dev, family):
    for pid in dhclient_pids(dev, family):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(20):
        if not dhclient_pids(dev, family):
            break
        time.sleep(.1)
    if dhclient_pids(dev, family):
        raise RuntimeError(f'Could not stop the DHCPv{family} client for {dev}')
    suffix = '6' if family == 6 else '4'
    try:
        os.unlink(f'/run/dhclient{suffix}-{dev}.pid')
    except FileNotFoundError:
        pass


def clear_routes(dev, family):
    flag = '-4' if family == 4 else '-6'
    for route in ip_json(flag, 'route', 'show', 'default'):
        if route.get('dev') != dev:
            continue
        cmd = ['ip', flag, 'route', 'del', 'default']
        if route.get('gateway'):
            cmd += ['via', route['gateway']]
        cmd += ['dev', dev]
        run(*cmd, check=False)


def sysctl(dev, key, value):
    path = f'/proc/sys/net/ipv6/conf/{dev}/{key}'
    try:
        with open(path, 'w', encoding='ascii') as f:
            f.write(str(value))
    except OSError as e:
        raise RuntimeError(
            f'Could not set {path}={value}: {e}. Check permissions and Docker/GNS3.'
        ) from e


def ipv6_autoconf(dev, enabled):
    try:
        with open('/proc/sys/net/ipv6/conf/all/forwarding', encoding='ascii') as f:
            forwarding = f.read().strip() != '0'
    except OSError:
        forwarding = False
    sysctl(dev, 'accept_ra', (2 if forwarding else 1) if enabled else 0)
    sysctl(dev, 'autoconf', 1 if enabled else 0)


def clear_global_ipv6(dev):
    # Keep link-local IPv6, remove global addresses from previous mode.
    for a in addresses(dev, 6):
        if a.get('scope') == 'link' or ipaddress.IPv6Address(a['local']).is_link_local:
            continue
        run('ip', '-6', 'addr', 'del', f"{a['local']}/{a['prefixlen']}", 'dev', dev, check=False)


def dhcp(dev, family, timeout=35):
    stop_dhcp(dev, family)

    suffix = '6' if family == 6 else '4'
    lease_file = f'/var/lib/dhcp/dhclient{suffix}-{dev}.leases'
    pid_file = f'/run/dhclient{suffix}-{dev}.pid'

    os.makedirs('/var/lib/dhcp', exist_ok=True)

    cmd = [
        'dhclient', f'-{family}', '-v', '-1',
        '-pf', pid_file,
        '-lf', lease_file,
        dev
    ]

    p = run(*cmd, check=False, timeout=timeout)

    if p.returncode:
        raise RuntimeError(
            (p.stderr or p.stdout or 'The DHCP server did not respond').strip()
        )


def read4(dev):
    aa = addresses(dev, 4)
    a = aa[0] if aa else None
    mask = str(ipaddress.IPv4Network(f"0.0.0.0/{a['prefixlen']}").netmask) if a else ''
    return (
        a['local'] if a else '',
        mask,
        gateway(dev, 4),
        ', '.join(x for x in dns_servers() if ipaddress.ip_address(x).version == 4),
        bool(dhclient_pids(dev, 4)),
    )


def load_saved_config():
    if not os.path.isfile(CONFIG_FILE):
        return {}
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_saved_config(data):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp_path = CONFIG_FILE + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, CONFIG_FILE)


def delete_saved_interface(dev):
    data = load_saved_config()
    if dev in data:
        del data[dev]
        save_saved_config(data)


def apply4_params(dev, selected_mode, raw_ip, raw_mask, raw_gw, raw_dns, dhcp_timeout=35):
    if selected_mode == 'dhcp':
        stop_dhcp(dev, 4)
        clear_routes(dev, 4)
        run('ip', '-4', 'addr', 'flush', 'dev', dev)
        run('ip', 'link', 'set', dev, 'up')
        dhcp(dev, 4, timeout=dhcp_timeout)
        return {
            'mode': 'dhcp',
            'ip': '',
            'mask': '255.255.255.0',
            'gw': '',
            'dns': [],
        }

    addr = ipaddress.IPv4Address(raw_ip.strip())
    prefix = ipaddress.IPv4Network('0.0.0.0/' + raw_mask.strip()).prefixlen
    router = raw_gw.strip()
    if router:
        ipaddress.IPv4Address(router)
    servers = parse_dns(raw_dns, 4)
    stop_dhcp(dev, 4)
    clear_routes(dev, 4)
    run('ip', '-4', 'addr', 'flush', 'dev', dev)
    run('ip', '-4', 'addr', 'add', f'{addr}/{prefix}', 'dev', dev)
    run('ip', 'link', 'set', dev, 'up')
    if router:
        run('ip', '-4', 'route', 'replace', 'default', 'via', router, 'dev', dev)
    set_family_dns(4, servers)
    return {
        'mode': 'static',
        'ip': str(addr),
        'mask': str(ipaddress.IPv4Network(f'0.0.0.0/{prefix}').netmask),
        'gw': router,
        'dns': servers,
    }


def apply4(dhcp_timeout=35):
    dev = iface.get()
    return apply4_params(
        dev,
        mode4.get(),
        ip4.get(),
        mask4.get(),
        gw4.get(),
        dns4.get(),
        dhcp_timeout=dhcp_timeout,
    )


def clear_static_ipv6_default(dev):
    for route in ip_json('-6', 'route', 'show', 'default'):
        if route.get('dev') != dev:
            continue

        # Preserve routes learned through RA.
        if route.get('protocol') == 'ra':
            continue

        cmd = ['ip', '-6', 'route', 'del', 'default']

        if route.get('gateway'):
            cmd += ['via', route['gateway']]

        cmd += ['dev', dev]
        run(*cmd, check=False)


def apply6_params(dev, selected, raw_ip6, raw_prefix6, raw_gw6, raw_dns6, dhcp_timeout=35):
    if selected == 'static':
        interface = ipaddress.IPv6Interface(f'{raw_ip6.strip()}/{raw_prefix6.strip()}')
        if interface.ip.is_link_local or interface.ip.is_multicast or interface.ip.is_unspecified:
            raise ValueError('The static address must be a valid unicast IPv6 address (not link-local).')
        router = raw_gw6.strip()
        if router:
            ipaddress.IPv6Address(router)
        servers = parse_dns(raw_dns6, 6)
        stop_dhcp(dev, 6)
        ipv6_autoconf(dev, False)
        clear_routes(dev, 6)
        clear_global_ipv6(dev)
        run('ip', 'link', 'set', dev, 'up')
        run('ip', '-6', 'addr', 'add', str(interface), 'dev', dev)
        if router:
            run('ip', '-6', 'route', 'replace', 'default', 'via', router, 'dev', dev)
        set_family_dns(6, servers)
        return {
            'mode': 'static',
            'ip': str(interface.ip),
            'prefix': str(interface.network.prefixlen),
            'gw': router,
            'dns': servers,
        }

    if selected == 'slaac':
        stop_dhcp(dev, 6)
        clear_static_ipv6_default(dev)
        clear_global_ipv6(dev)
        ipv6_autoconf(dev, True)
        run('ip', 'link', 'set', dev, 'up')
        solicit_ipv6_router(dev)
        return {
            'mode': 'slaac',
            'ip': '',
            'prefix': '64',
            'gw': '',
            'dns': [],
        }

    stop_dhcp(dev, 6)
    clear_static_ipv6_default(dev)
    clear_global_ipv6(dev)
    # RA is needed for IPv6 default gateway even when DHCPv6 supplies address.
    try:
        with open('/proc/sys/net/ipv6/conf/all/forwarding', encoding='ascii') as f:
            forwarding = f.read().strip() != '0'
    except OSError:
        forwarding = False
    sysctl(dev, 'accept_ra', 2 if forwarding else 1)
    sysctl(dev, 'autoconf', 0)
    run('ip', 'link', 'set', dev, 'up')
    solicit_ipv6_router(dev)
    dhcp(dev, 6, timeout=dhcp_timeout)
    return {
        'mode': 'dhcp6',
        'ip': '',
        'prefix': '64',
        'gw': '',
        'dns': [],
    }


def apply6(dhcp_timeout=35):
    dev = iface.get()
    return apply6_params(
        dev,
        mode6.get(),
        ip6.get(),
        prefix6.get(),
        gw6.get(),
        dns6.get(),
        dhcp_timeout=dhcp_timeout,
    )


def persist_interface_family(dev, family, family_cfg):
    data = load_saved_config()
    entry = data.get(dev)
    if not isinstance(entry, dict):
        entry = {}
    entry[f'ipv{family}'] = family_cfg
    data[dev] = entry
    save_saved_config(data)


def restore_saved_configs(wait_seconds=10):
    """Restore saved settings for available interfaces after the container starts."""
    saved = load_saved_config()
    if not saved:
        return

    deadline = time.monotonic() + wait_seconds
    available = set()
    while time.monotonic() < deadline:
        try:
            available = set(interfaces())
        except Exception:
            available = set()
        if set(saved.keys()).issubset(available):
            break
        time.sleep(0.5)

    for dev, cfg in saved.items():
        if dev not in available or not isinstance(cfg, dict):
            continue

        cfg4 = cfg.get('ipv4')
        if isinstance(cfg4, dict) and cfg4.get('mode'):
            try:
                dns_str = ', '.join(cfg4.get('dns') or [])
                apply4_params(
                    dev,
                    cfg4.get('mode', 'dhcp'),
                    cfg4.get('ip', ''),
                    cfg4.get('mask', '255.255.255.0'),
                    cfg4.get('gw', ''),
                    dns_str,
                    dhcp_timeout=8,
                )
            except Exception as e:
                print(f'Warning: could not restore IPv4 on {dev}: {e}', file=sys.stderr)

        cfg6 = cfg.get('ipv6')
        if isinstance(cfg6, dict) and cfg6.get('mode'):
            try:
                dns_str = ', '.join(cfg6.get('dns') or [])
                apply6_params(
                    dev,
                    cfg6.get('mode', 'slaac'),
                    cfg6.get('ip', ''),
                    cfg6.get('prefix', '64'),
                    cfg6.get('gw', ''),
                    dns_str,
                    dhcp_timeout=8,
                )
            except Exception as e:
                print(f'Warning: could not restore IPv6 on {dev}: {e}', file=sys.stderr)


def parse_args(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--restore', action='store_true')
    args, _ = parser.parse_known_args(argv)
    return args


ARGS = parse_args(sys.argv[1:])
if ARGS.restore:
    restore_saved_configs()
    sys.exit(0)


def refresh_status6():
    """Update the IPv6 status only; leave the input fields unchanged."""
    dev = iface.get()
    if not dev:
        status6.set('No adapter selected')
        return

    try:
        aa = addresses(dev, 6)
        router = gateway(dev, 6)
        active = bool(dhclient_pids(dev, 6))

        lines = [
            f"{x['local']}/{x['prefixlen']} ({x.get('scope', '?')})"
            for x in aa
        ]

        status6.set(
            'IPv6 addresses:\n'
            + ('\n'.join(lines) if lines else 'none')
            + '\nGateway: ' + (router or 'not set')
            + '\nDHCPv6: ' + ('active' if active else 'inactive')
        )

    except Exception as e:
        status6.set(f'Could not load IPv6 status: {e}')


ipv6_refresh_job = None
ipv6_refresh_remaining = 0


def stop_ipv6_auto_refresh():
    global ipv6_refresh_job, ipv6_refresh_remaining

    if ipv6_refresh_job is not None:
        root.after_cancel(ipv6_refresh_job)
        ipv6_refresh_job = None

    ipv6_refresh_remaining = 0


def ipv6_auto_refresh():
    global ipv6_refresh_job, ipv6_refresh_remaining

    ipv6_refresh_job = None

    if ipv6_refresh_remaining <= 0:
        return

    refresh_status6()
    ipv6_refresh_remaining -= 1

    if ipv6_refresh_remaining > 0:
        ipv6_refresh_job = root.after(2000, ipv6_auto_refresh)


def start_ipv6_auto_refresh():
    global ipv6_refresh_remaining

    stop_ipv6_auto_refresh()

    # Refresh 15 times at 2-second intervals (30 seconds total).
    ipv6_refresh_remaining = 15
    ipv6_auto_refresh()


def populate_fields_from_saved_or_live(dev):
    saved_dev = load_saved_config().get(dev) if isinstance(load_saved_config().get(dev), dict) else {}
    saved4 = saved_dev.get('ipv4') if isinstance(saved_dev.get('ipv4'), dict) else {}
    saved6 = saved_dev.get('ipv6') if isinstance(saved_dev.get('ipv6'), dict) else {}

    a, mask, router, dns, active = read4(dev)
    if saved4.get('mode') == 'static':
        ip4.set(saved4.get('ip') or a)
        mask4.set(saved4.get('mask') or mask or '255.255.255.0')
        gw4.set(saved4.get('gw') if saved4.get('gw') is not None else router)
        dns4.set(', '.join(saved4.get('dns') or []) if saved4.get('dns') else dns)
        mode4.set('static')
    elif saved4.get('mode') == 'dhcp':
        ip4.set(a)
        mask4.set(mask or '255.255.255.0')
        gw4.set(router)
        dns4.set(dns)
        mode4.set('dhcp')
    else:
        ip4.set(a)
        mask4.set(mask or '255.255.255.0')
        gw4.set(router)
        dns4.set(dns)
        mode4.set('dhcp' if active else 'static')

    status4.set(
        f'Address: {a or "not set"}\nSubnet mask: {mask or "not set"}\n'
        f'Gateway: {router or "not set"}\nDNS: {dns or "not set"}\n'
        f'DHCPv4: {"active" if active else "inactive"}'
    )

    aa = addresses(dev, 6)
    global_addrs = [x for x in aa if x.get('scope') != 'link']
    ra = open(f'/proc/sys/net/ipv6/conf/{dev}/accept_ra').read().strip()
    auto = open(f'/proc/sys/net/ipv6/conf/{dev}/autoconf').read().strip()
    live_mode6 = 'dhcp6' if dhclient_pids(dev, 6) else ('slaac' if ra != '0' and auto != '0' else 'static')

    if saved6.get('mode') == 'static':
        ip6.set(saved6.get('ip') or (global_addrs[0]['local'] if global_addrs else ''))
        prefix6.set(saved6.get('prefix') or (str(global_addrs[0]['prefixlen']) if global_addrs else '64'))
        gw6.set(saved6.get('gw') if saved6.get('gw') is not None else gateway(dev, 6))
        dns6.set(
            ', '.join(saved6.get('dns') or [])
            if saved6.get('dns')
            else ', '.join(x for x in dns_servers() if ipaddress.ip_address(x).version == 6)
        )
        mode6.set('static')
    else:
        if global_addrs:
            ip6.set(global_addrs[0]['local'])
            prefix6.set(str(global_addrs[0]['prefixlen']))
        else:
            ip6.set('')
            prefix6.set('64')
        gw6.set(gateway(dev, 6))
        dns6.set(', '.join(x for x in dns_servers() if ipaddress.ip_address(x).version == 6))
        mode6.set(saved6.get('mode') or live_mode6)

    lines = [f"{x['local']}/{x['prefixlen']} ({x.get('scope', '?')})" for x in aa]
    status6.set(
        'IPv6 addresses:\n' + ('\n'.join(lines) if lines else 'none') +
        '\nGateway: ' + (gateway(dev, 6) or 'not set') +
        '\nDHCPv6: ' + ('active' if dhclient_pids(dev, 6) else 'inactive')
    )


def refresh():
    dev = iface.get()
    if not dev:
        status4.set('No adapter selected')
        status6.set('No adapter selected')
        return
    try:
        populate_fields_from_saved_or_live(dev)
    except Exception as e:
        status4.set(f'Could not load status: {e}')
        status6.set(f'Could not load status: {e}')


def apply(family):
    dev = iface.get()
    if dev not in interfaces():
        messagebox.showerror('Error', 'Invalid network interface')
        return

    stop_ipv6_auto_refresh()

    try:
        selected6 = mode6.get() if family == 6 else None

        saved_family_cfg = apply4() if family == 4 else apply6()
        persist_interface_family(dev, family, saved_family_cfg)

        refresh()

        if family == 6 and selected6 in ('slaac', 'dhcp6'):
            start_ipv6_auto_refresh()

        msg = f'IPv{family} settings were applied and saved.'

        if family == 6 and selected6 in ('slaac', 'dhcp6'):
            msg += (
                '\nThe current IPv6 settings will refresh automatically '
                'for 30 seconds.'
            )

        messagebox.showinfo('Done', msg)

    except subprocess.TimeoutExpired:
        refresh()
        messagebox.showerror(
            'Error',
            'The DHCP client timed out.'
        )

    except Exception as e:
        refresh()
        messagebox.showerror('Configuration error', str(e))


def forget_saved_config():
    dev = iface.get()
    if not dev:
        return
    delete_saved_interface(dev)
    refresh()
    messagebox.showinfo('Deleted', f'Saved settings for {dev} were deleted.')


root = tk.Tk()
root.title('Network Settings – IPv4 / IPv6')
root.geometry('620x620')
main = ttk.Frame(root, padding=12)
main.pack(fill='both', expand=True)
iface = tk.StringVar()
mode4 = tk.StringVar(value='dhcp')
ip4 = tk.StringVar()
mask4 = tk.StringVar(value='255.255.255.0')
gw4 = tk.StringVar()
dns4 = tk.StringVar()
status4 = tk.StringVar()
mode6 = tk.StringVar(value='slaac')
ip6 = tk.StringVar()
prefix6 = tk.StringVar(value='64')
gw6 = tk.StringVar()
dns6 = tk.StringVar()
status6 = tk.StringVar()

ttk.Label(main, text='Network interface').pack(anchor='w')
combo = ttk.Combobox(main, textvariable=iface, values=interfaces(), state='readonly')
combo.pack(fill='x', pady=(2, 10))
if combo['values']:
    iface.set(combo['values'][0])
notebook = ttk.Notebook(main)
notebook.pack(fill='both', expand=True)
tab4 = ttk.Frame(notebook, padding=10)
tab6 = ttk.Frame(notebook, padding=10)
notebook.add(tab4, text='IPv4')
notebook.add(tab6, text='IPv6')


def field(parent, label, variable):
    row = ttk.Frame(parent)
    row.pack(fill='x', pady=3)
    ttk.Label(row, text=label, width=20).pack(side='left')
    entry = ttk.Entry(row, textvariable=variable)
    entry.pack(side='left', fill='x', expand=True)
    return entry


ttk.Radiobutton(tab4, text='Obtain an address automatically (DHCP)', variable=mode4, value='dhcp').pack(anchor='w')
ttk.Radiobutton(tab4, text='Static IPv4 address', variable=mode4, value='static').pack(anchor='w', pady=(2, 8))
entries4 = [
    field(tab4, 'IP address', ip4),
    field(tab4, 'Subnet mask', mask4),
    field(tab4, 'Default gateway', gw4),
    field(tab4, 'IPv4 DNS servers', dns4),
]


def update4(*_):
    for entry in entries4:
        entry.configure(state='normal' if mode4.get() == 'static' else 'disabled')


mode4.trace_add('write', update4)
ttk.Button(tab4, text='Apply IPv4', command=lambda: apply(4)).pack(fill='x', pady=(10, 4))
ttk.Label(tab4, text='Current configuration:', font=('Sans', 10, 'bold')).pack(anchor='w', pady=(10, 2))
ttk.Label(tab4, textvariable=status4, justify='left').pack(anchor='w')

ttk.Radiobutton(tab6, text='Static IPv6 address', variable=mode6, value='static').pack(anchor='w')
ttk.Radiobutton(tab6, text='SLAAC (Router Advertisement)', variable=mode6, value='slaac').pack(anchor='w')
ttk.Radiobutton(tab6, text='DHCPv6 (gateway from RA)', variable=mode6, value='dhcp6').pack(anchor='w', pady=(0, 7))
entries6 = [
    field(tab6, 'IPv6 address', ip6),
    field(tab6, 'Prefix (e.g. 64)', prefix6),
    field(tab6, 'Default gateway', gw6),
    field(tab6, 'IPv6 DNS servers', dns6),
]


def update6(*_):
    for entry in entries6:
        entry.configure(state='normal' if mode6.get() == 'static' else 'disabled')


mode6.trace_add('write', update6)
ttk.Button(tab6, text='Apply IPv6', command=lambda: apply(6)).pack(fill='x', pady=(10, 4))
ttk.Label(tab6, text='Current configuration:', font=('Sans', 10, 'bold')).pack(anchor='w', pady=(10, 2))
ttk.Label(tab6, textvariable=status6, justify='left', wraplength=560).pack(anchor='w')

btn_row = ttk.Frame(main)
btn_row.pack(fill='x', pady=(8, 0))
ttk.Button(btn_row, text='Refresh current settings', command=refresh).pack(side='left', fill='x', expand=True, padx=(0, 4))
ttk.Button(btn_row, text='Delete saved settings', command=forget_saved_config).pack(side='left', padx=(4, 0))


def on_interface_changed(event):
    stop_ipv6_auto_refresh()
    refresh()


combo.bind('<<ComboboxSelected>>', on_interface_changed)

refresh()
update4()
update6()
root.mainloop()

