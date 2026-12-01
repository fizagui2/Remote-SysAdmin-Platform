function togglePassword(inputId, buttonElement) {
    const passwordField = document.getElementById(inputId);
    if (!passwordField) {
        return;
    }

    const isHidden = passwordField.type === 'password';
    passwordField.type = isHidden ? 'text' : 'password';

    if (buttonElement) {
        buttonElement.textContent = isHidden ? 'Hide' : 'Show';
        buttonElement.setAttribute('aria-pressed', String(isHidden));
    }
}