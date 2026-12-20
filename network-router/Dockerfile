FROM vyukovy-base

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        frr \
        frr-pythontools \
        wireguard \
        wireguard-tools \
        radvd \
        ndisc6 \
        easy-rsa \
        dnsmasq \
        conntrack \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/* \
    && printf "net.ipv4.ip_forward=1\nnet.ipv6.conf.all.forwarding=1\n" > /etc/sysctl.d/99-lab-router.conf

COPY lab-winbox.py /usr/local/bin/lab-winbox
RUN chmod 755 /usr/local/bin/lab-winbox

RUN touch /etc/lab-router