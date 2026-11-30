# Putting the Radar online

This runs the dashboard on a small Linux server in Microsoft Azure so anyone with the link can use it,
even when your laptop is off. It uses the same Docker setup as your laptop, plus **Caddy**, which gives
the site a free HTTPS certificate and renews it on its own.

**Cost:** Azure for Students comes with a $100 credit and a monthly allowance of free small virtual
machines (B1s, B2ats v2 and B2pts v2, 750 hours each per month, which is enough to run one all month).
The public IP address can use a few dollars a month of the credit. Check **Cost Management** in the
portal after the first few days, and set a budget alert.

Allow about an hour. Steps 1 to 3 happen in the Azure portal in your browser; the rest in PowerShell.

## 1. Turn on Azure for Students

Go to [azure.microsoft.com/free/students](https://azure.microsoft.com/free/students) and sign up with
your JMU email. No credit card is needed.

## 2. Create the server

In the [Azure portal](https://portal.azure.com), open **Virtual machines → Create → Azure virtual machine**:

| Setting | Choose |
|---|---|
| Resource group | Create new: `biotech-radar` |
| Virtual machine name | `biotech-radar` |
| Region | East US (or whatever's closest that lists the free sizes) |
| Image | **Ubuntu Server 24.04 LTS - x64** |
| Size | **B2ats v2** (or B1s). The portal marks the free sizes. |
| Authentication | **SSH public key**, key pair name `biotech-radar-key` |
| Inbound ports | Tick **HTTP (80)**, **HTTPS (443)** and **SSH (22)** |
| OS disk | Keep the default |

Click **Review + create → Create**, then **Download private key and create resource**. Save the `.pem`
file in your Downloads folder.

## 3. Give it a web address

When it's ready, open the VM's **Overview** page. Next to **DNS name**, click **Not configured**, type a
label such as `biotech-radar` and **Save**. Your address is now something like
`biotech-radar.eastus.cloudapp.azure.com`. Copy it; it's your `SITE_ADDRESS`.

## 4. Connect to the server

In PowerShell on your laptop:

```powershell
ssh -i $HOME\Downloads\biotech-radar-key.pem azureuser@biotech-radar.eastus.cloudapp.azure.com
```

Type `yes` the first time. If Windows complains the key's permissions are too open, run this once and try again:

```powershell
icacls $HOME\Downloads\biotech-radar-key.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"
```

## 5. Install Docker and add memory headroom

On the server (paste one block at a time):

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER

# The free sizes have about 1 GB of memory; 2 GB of swap keeps the nightly update from running out
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
exit
```

Then reconnect with the same `ssh` command so the Docker group takes effect.

## 6. Start the Radar

```bash
git clone https://github.com/cox4hm/biotech-pipeline-radar.git
cd biotech-pipeline-radar
cp .env.example .env
nano .env
```

In `.env`, set at least these (Ctrl+O, Enter to save, Ctrl+X to leave):

```
DB_PASSWORD=a-long-random-password
ADMIN_TOKEN=another-long-random-string
SITE_ADDRESS=biotech-radar.eastus.cloudapp.azure.com
```

Then:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose logs -f scheduler
```

The first load takes a few minutes for new-medicine trials, then about an hour for every study. Press
Ctrl+C to stop watching the log; the update keeps going.

## 7. Share it

Open `https://` plus your address. Send that link to anyone. The data refreshes itself every morning,
and a trial page fetches the full record the first time someone opens it.

## Updating to a new version

```bash
cd biotech-pipeline-radar
git pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Database changes apply themselves when the scheduler restarts.

## If something's wrong

| Symptom | Check |
|---|---|
| The browser can't reach the site | The VM is running, and ports 80 and 443 are open under **Networking** |
| Certificate error in the first minute | Caddy is still getting the certificate; wait a minute and reload |
| "No trial data loaded yet" | The first load is still running: `docker compose logs -f scheduler` |
| The server feels stuck | `free -h` should show the 2 GB of swap from step 5 |

The admin page is at `/admin` and needs the `ADMIN_TOKEN` from `.env`. Never commit `.env` to GitHub.
