/* REGISTER PAGE FUNCTION */
const registerPasswordField = document.getElementById('password');
const toggleButton = document.getElementById('togglePassword');
const eyeIcon = document.getElementById('eyeIcon');

if (registerPasswordField && toggleButton) {
    toggleButton.addEventListener('click', function () {
        const isHidden = registerPasswordField.type === 'password';
        registerPasswordField.type = isHidden ? 'text' : 'password';
        if (eyeIcon) {
            eyeIcon.classList.toggle('fa-eye', !isHidden);
            eyeIcon.classList.toggle('fa-eye-slash', isHidden);
        }
    });
}
