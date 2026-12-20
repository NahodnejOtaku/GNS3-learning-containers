FROM network-base

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        openssh-server \
        bind9 \
        bind9-utils \
        isc-dhcp-server \
        nginx \
        vsftpd \
        postfix \
        mailutils \
        samba \
        nfs-kernel-server \
        easy-rsa \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*