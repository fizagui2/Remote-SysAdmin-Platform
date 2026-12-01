let availableDevices = [];
let deviceSortOrder = "active";

function renderDeviceOptionHelper(optionLink){
    optionLink.addEventListener("click", function(event){
        event.preventDefault(); // to prevent the <a> href default

    });
}

function renderDevicesByStatus(){
    const optionLink = document.getElementById();
    switch(optionLink){
        case "online-devices":
                renderDeviceOptionHelper(optionLink)
                return;
        case "offline-devices":

            return;
        case "name-asc-devices":
            return;
        case "name-desc-devices":
            return;
        default:
            return 0;
    }
    
    
    
}

// ONLINE FIRST DEVICE SORTED 
// OFFLINE FIRST DEVICE SORTED
// NAME ASC DEVICE SORTED
// NAME DESC DEVICE SORTED


/*
const devices = document.getElementById("computers-container");
    if (!devices){ return; }
    const sortedDevicesByStatus = [...availableDevices];
    sortedDevicesByStatus.sort((a, b) => {
        switch(deviceSortOrder){
            case "":
                return;
            case "":
                return;
            case "":
                return;
            default:
                return 0;
        }
    });

*/