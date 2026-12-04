export interface AvatarMetadataUser {
  avatar_url?: string | null;
  user_metadata?: {
    avatar_url?: string | null;
    picture?: string | null;
    full_name?: string | null;
    name?: string | null;
  } | null;
  identities?: Array<{
    provider?: string | null;
    identity_data?: {
      avatar_url?: string | null;
      picture?: string | null;
    } | null;
  }> | null;
}

/**
 * Validate that an avatar URL is a safe HTTP(S) image URL.
 */
export function isValidAvatarUrl(rawUrl?: string | null): rawUrl is string {
  if (!rawUrl || typeof rawUrl !== "string") return false;
  const trimmed = rawUrl.trim();
  if (!trimmed || trimmed.length > 1024) return false;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

/**
 * Extract the Google profile picture URL from ParkKaro user data or Supabase user_metadata.
 * Priority: user.avatar_url -> user.user_metadata.avatar_url -> user.user_metadata.picture.
 */
export function extractAvatarUrl(user?: AvatarMetadataUser | null): string | null {
  if (!user) return null;
  const candidates: Array<string | null | undefined> = [
    user.avatar_url,
    user.user_metadata?.avatar_url,
    user.user_metadata?.picture,
  ];
  if (Array.isArray(user.identities)) {
    for (const ident of user.identities) {
      candidates.push(ident?.identity_data?.avatar_url, ident?.identity_data?.picture);
    }
  }
  for (const candidate of candidates) {
    if (isValidAvatarUrl(candidate)) {
      return candidate.trim();
    }
  }
  return null;
}

/**
 * Compute 1-2 uppercase initials for the default avatar fallback.
 */
export function getUserInitials(name?: string | null, email?: string | null): string {
  const cleanedName = (name || "").trim();
  if (cleanedName) {
    const parts = cleanedName.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
    }
    return parts[0].slice(0, 2).toUpperCase();
  }
  const cleanedEmail = (email || "").trim();
  if (cleanedEmail) {
    return cleanedEmail[0].toUpperCase();
  }
  return "P";
}
