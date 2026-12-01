import { escapeHTML } from './escape_html.js';

export let availableDevices = [];

/* >> HELPER FUNCTION FOR STATUS */
export function getDeviceStatus(computer) {
    const lastSeen = new Date(computer.last_seen);
    const now = new Date();
    const secondsAgo = (now - lastSeen) / 1000;
    return secondsAgo < 60 ? "Online" : "Offline";
}
/* >> HELPER FUNCTION FOR CREATING DEVICE CARDS */
export function renderAvailableDevices(devices){
    const computersContainer = document.getElementById("computers-container");
    computersContainer.innerHTML = "";

    devices.forEach(computer => {
        const report = computer.report || {};
        const status = getDeviceStatus(computer);
        const card = document.createElement("div");

        card.classList.add("device-card");
        card.innerHTML = `
            <div class="device-picture">
                <img src="${COMPUTER_IMAGE}"
                     alt="${escapeHTML(computer.hostname)} Device picture">
            </div>

            <h3>${escapeHTML(computer.hostname)}</h3>

            <div class="device-status">
                <span class="status ${status === "Online" ? "status-online" : "status-offline"}">
                    ${status}
                </span>
            </div>

            <div class="device-info">
                <p><strong>IP:</strong> ${escapeHTML(report.IpAddress ?? "N/A")}</p>
                <p><strong>OS:</strong> ${escapeHTML(report.WindowsVersion ?? "N/A")}</p>
                <p><strong>CPU:</strong> ${escapeHTML(report.CpuModel ?? "N/A")}</p>
                <p><strong>Cores:</strong> ${escapeHTML(report.CpuCores ?? "N/A")}</p>
                <p><strong>RAM:</strong> ${escapeHTML(report.TotalRamGb ?? "N/A")}</p>
                <p><strong>LAST SEEN:</strong> ${escapeHTML(computer.last_seen ?? "N/A")}</p>
            </div>

            <div class="see-device-button">
                <button class="container-buttons-main btn rounded-pill px-3">
                    <strong>View Computer</strong>
                </button>
            </div>
        `;

        card.querySelector(".see-device-button button")
            .addEventListener("click", () => {
                window.location.href =
                    `/device-details-${encodeURIComponent(computer.hostname)}/`;
            });
        computersContainer.appendChild(card);
    });
}


/* LOADING COMPUTERS FUNCTION */
export function LoadAvailableComputers() {
    fetch("/api/agent/computers/")
        .then(response => {
            if (!response.ok) { throw new Error("Could not retrieve devices."); }
            return response.json();
        })
        .then(data => {
            availableDevices = data.computers || [];
            // Render devices
            renderAvailableDevices(availableDevices);
        })
        .catch(error => {
            console.error("Could not retrieve computers:", error);
        });
}