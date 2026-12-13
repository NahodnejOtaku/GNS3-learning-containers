FROM ghcr.io/gns3/webterm:latest

ENV DEBIAN_FRONTEND=noninteractive

RUN rm -f /etc/apt/apt.conf.d/docker-clean \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        firefox-esr \
        wireshark \
        unzip \
        xfe \
        xfe-themes \
        dnsutils \
        bind9-dnsutils \
        nmap \
        netcat-openbsd \
        socat \
        traceroute \
        mtr \
        tcpdump \
        iproute2 \
        iputils-ping \
        net-tools \
        ethtool \
        curl \
        wget \
        openssh-client \
        openvpn \
        telnet \
        nftables \
        iptables \
        isc-dhcp-client \
        python3 \
        python3-pip \
        python3-scapy \
        python3-tk \
        tk8.6-blt2.5 \
        libxss1 \
        nano \
        vim \
        less \
        procps \
    && pip3 install --break-system-packages requests \
    && rm -rf /var/lib/apt/lists/*

COPY network-settings.py /usr/local/bin/network-settings
RUN chmod 755 /usr/local/bin/network-settings

COPY firewall/lab /usr/local/bin/lab
RUN chmod 755 /usr/local/bin/lab

COPY firewall/lab-network-reset /usr/local/bin/lab-network-reset
RUN chmod 755 /usr/local/bin/lab-network-reset

COPY firewall/default-rules.nft /opt/lab/default-rules.nft

COPY wallpaper.png /usr/share/backgrounds/netacad.png
COPY system.jwmrc.1.12 /opt/lab/system.jwmrc.tmpl
COPY policies.json /usr/lib/firefox-esr/distribution/policies.json

COPY init-clean-firefox.sh /etc/init.sh
RUN chmod 755 /etc/init.sh

VOLUME ["/root"]

ENTRYPOINT ["/etc/init.sh"]
CMD []
