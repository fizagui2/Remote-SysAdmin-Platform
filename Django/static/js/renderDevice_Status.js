import { availableDevices, renderAvailableDevices, getDeviceStatus } from "./load_devices";

/* >> CURRENT SORTING ORDER VARIABLE */
let deviceSortOrder = "active";

function SortDevicesFunction(sortType){
    const sortedDevices = [...availableDevices];
    switch(sortType){
        case "online-devices":
            sortedDevices.sort((a, b) => {
                return getDeviceStatus(a) === "Online" ? -1 : 1;
            });
            break;
        case "offline-devices":
            sortedDevices.sort((a, b) => {
                return getDeviceStatus(a) === "Offline" ? -1 : 1;
            });
            break;
        case "name-asc-devices":
            sortedDevices.sort((a, b) => {
                return a.hostname.localeCompare(b.hostname);
            });
            break;
        case "name-desc-devices":
            sortedDevices.sort((a, b) => {
                return b.hostname.localeCompare(a.hostname);
            });
            break;
        default:
            sortedDevices.sort((a, b) => {
                return getDeviceStatus(a) === "Online" ? -1 : 1;
            });
            break;
    }
    renderAvailableDevices(sortedDevices);
    deviceSortOrder = sortType;
}

function RenderDevicesByStatus(){
    const sortingOptions = [
        "online-devices",
        "offline-devices",
        "name-asc-devices",
        "name-desc-devices"
    ];
    sortingOptions.forEach(optionId => {
        const optionLink = document.getElementById(optionId);
        if(!optionLink){ return; }
        optionLink.addEventListener("click", event => {
            event.preventDefault();
            sortedDevices(optionId);
        });
    });
}

document.addEventListener("DOMContentLoaded", () => {
    RenderDevicesByStatus();
});

// function renderDevicesByStatus(){
//     const optionLink = document.getElementById();
//     switch(optionLink){
//         case "online-devices":
//             // ONLINE FIRST DEVICE SORTED 
//             renderDeviceOptionHelper(optionLink);
//             return;
//         case "offline-devices":
//             // OFFLINE FIRST DEVICE SORTED
//             renderDeviceOptionHelper(optionLink);
//             return;
//         case "name-asc-devices":
//             // NAME ASC DEVICE SORTED
//             renderDeviceOptionHelper(optionLink);
//             return;
//         case "name-desc-devices":
//             // NAME DESC DEVICE SORTED
//             renderDeviceOptionHelper(optionLink);
//             return;
//         default:
//             return 0;
//     }
// }


// function renderDeviceOptionHelper(optionLink){
//     const itemList = document.getElementById("computers-container");
//     optionLink.addEventListener("click", function(event){
//         event.preventDefault(); // to prevent the <a> href default
//         const items = Array.from(itemList.getElementsByTagName("div"));
//         items.sort((a, b))
//     });
// }