export function isNonEmpty(value: string | null | undefined): boolean {
  return Boolean(value && value.trim().length > 0);
}

export function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());
}

export function validateLoginInput(email: string, password: string): string | null {
  if (!isValidEmail(email)) return "Please enter a valid work email address.";
  if (!isNonEmpty(password)) return "Please enter your password.";
  return null;
}

export function validatePasswordResetInput(otp: string, newPassword: string): string | null {
  if (!/^\d{6}$/.test(otp.trim())) return "Enter the 6-digit verification code.";
  if (newPassword.length < 8) return "Password must be at least 8 characters.";
  return null;
}
