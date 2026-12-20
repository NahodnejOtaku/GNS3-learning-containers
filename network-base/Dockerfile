FROM ghcr.io/gns3/webterm:latest AS webterm

RUN apt-get update \
    && apt-get purge -y firefox-esr \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*

# Flatten the cleaned webterm filesystem so its original Firefox layer is not inherited.
FROM scratch
COPY --from=webterm / /

ENV PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
VOLUME ["/root"]

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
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
    && pip3 install --break-system-packages --no-cache-dir requests \
    && apt-get autoremove -y --purge \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/* /root/.cache/pip

COPY network-settings.py /usr/local/bin/network-settings
RUN chmod 755 /usr/local/bin/network-settings

COPY firewall/lab /usr/local/bin/lab
RUN chmod 755 /usr/local/bin/lab

COPY firewall/lab-network-reset /usr/local/bin/lab-network-reset
RUN chmod 755 /usr/local/bin/lab-network-reset

COPY firewall/default-rules.nft /opt/lab/default-rules.nft

COPY Internet_map_1024.jpeg /usr/share/backgrounds/wallpaper.jpeg
COPY system.jwmrc.1.12 /opt/lab/system.jwmrc.tmpl

COPY init-clean-firefox.sh /etc/init.sh
RUN chmod 755 /etc/init.sh

VOLUME ["/root"]

ENTRYPOINT ["/etc/init.sh"]
CMD []
