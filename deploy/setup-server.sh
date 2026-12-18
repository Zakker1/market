#!/bin/sh
# One-time preparation of a fresh Ubuntu 24.04 server (run as root once, then work as the user "sauda"):
#   curl -fsSL https://raw.githubusercontent.com/Zakker1/market/master/deploy/setup-server.sh -o setup.sh
#   sudo sh setup.sh "ssh-ed25519 AAAA... your-key"
# Installs Docker, a firewall open only for SSH/HTTP/HTTPS, fail2ban, automatic security updates and swap;
# turns off password login over SSH (only keys). Check that your key works before closing the root session.
set -eu
KEY=${1:?pass your public SSH key as the first argument}
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get -y upgrade
apt-get -y install ca-certificates curl git ufw fail2ban unattended-upgrades
timedatectl set-timezone Asia/Almaty || true

# Docker from the official repository
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Working user with the SSH key and Docker rights
id sauda >/dev/null 2>&1 || adduser --disabled-password --gecos "" sauda
usermod -aG docker sauda
install -d -m 700 -o sauda -g sauda /home/sauda/.ssh
echo "$KEY" >> /home/sauda/.ssh/authorized_keys
chown sauda:sauda /home/sauda/.ssh/authorized_keys && chmod 600 /home/sauda/.ssh/authorized_keys

# SSH: keys only, no root login
cat > /etc/ssh/sshd_config.d/10-sauda.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
CONF
systemctl reload ssh || systemctl reload sshd

# Firewall. Docker publishes only 80/443 (Caddy); the database and monitoring have no published ports.
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

systemctl enable --now fail2ban
dpkg-reconfigure -f noninteractive unattended-upgrades

# 4 GB swap: builds and GlitchTip migrations do not fail for lack of memory
if [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

# Code
sudo -u sauda git clone https://github.com/Zakker1/market.git /home/sauda/market || true
echo "Готово. Дальше: ssh sauda@<IP>, cd market, cp deploy/env.example deploy/.env, заполнить, sh deploy/deploy.sh"
