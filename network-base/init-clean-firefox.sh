#!/bin/sh

[ "$$" -eq 1 ] && exec dumb-init -- "$0" "$@"

cd
export SHELL=/bin/bash

# Vyčištění cache Firefoxu v trvalém /root svazku
rm -rf /root/.cache/mozilla/firefox

# Obnovení síťové konfigurace
if [ -x /usr/local/bin/network-settings ]; then
    /usr/local/bin/network-settings --restore || true
fi

# Výchozí firewall vypnutý
if command -v nft >/dev/null 2>&1; then
    nft flush ruleset >/dev/null 2>&1 || true
fi

# Router image
if [ -f /etc/lab-router ]; then
    sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
    sysctl -w net.ipv4.conf.all.forwarding=1 >/dev/null 2>&1 || true
    sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null 2>&1 || true
fi

# Generování JWM menu (položky routeru pouze pokud existuje /etc/lab-router)
JWM_TMPL="/opt/lab/system.jwmrc.tmpl"
JWM_OUT="/etc/jwm/system.jwmrc"

if [ -f "$JWM_TMPL" ]; then
    if [ -f /etc/lab-router ]; then
        ROUTER_XML='        <Program icon="preferences-system-network" label="Lab WinBox">/usr/local/bin/lab-winbox</Program>'
    else
        ROUTER_XML=''
    fi

    if command -v firefox-esr >/dev/null 2>&1; then
        FIREFOX_XML='        <Program icon="firefox" label="Firefox">firefox</Program>'
    else
        FIREFOX_XML=''
    fi

    python3 - "$JWM_TMPL" "$JWM_OUT" "$ROUTER_XML" "$FIREFOX_XML" <<'PY'
import sys

tmpl_path, out_path, router_xml, firefox_xml = sys.argv[1:5]
with open(tmpl_path, "r", encoding="utf-8") as f:
    content = f.read()

content = content.replace("<!-- ROUTER_MENU_ITEMS -->", router_xml)
content = content.replace("<!-- FIREFOX_MENU_ITEM -->", firefox_xml)

with open(out_path, "w", encoding="utf-8") as f:
    f.write(content)
PY
fi

# Aliasy
if ! grep -q "capture-dns" /root/.bashrc 2>/dev/null; then
cat >> /root/.bashrc <<'EOF'

alias capture='tcpdump -i eth0 -nn'
alias capture-dns='tcpdump -i eth0 -nn port 53'
alias capture-dhcp='tcpdump -i eth0 -nn port 67 or port 68'
alias capture-http='tcpdump -i eth0 -nn port 80'
alias capture-https='tcpdump -i eth0 -nn port 443'
alias capture-ospf='tcpdump -i eth0 -nn proto ospf'
EOF
fi

# Start JWM
if wmctrl -m >/dev/null 2>&1; then
    exec sleep infinity
else
    exec jwm
fi
