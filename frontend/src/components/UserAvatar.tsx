"use client";

import React, { useEffect, useState } from "react";
import { User } from "lucide-react";
import { getUserInitials, isValidAvatarUrl } from "@/lib/avatar";

interface UserAvatarProps {
  src?: string | null;
  name?: string | null;
  email?: string | null;
  sizeClass?: string;
  textSizeClass?: string;
  className?: string;
}

/**
 * Renders the user's Google profile picture with a graceful default avatar fallback
 * when no valid URL exists or if the image fails to load.
 */
export default function UserAvatar({
  src,
  name,
  email,
  sizeClass = "w-8 h-8",
  textSizeClass = "text-xs",
  className = "",
}: UserAvatarProps) {
  const validSrc = isValidAvatarUrl(src) ? src.trim() : null;
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [validSrc]);

  const label = (name || email || "ParkKaro User").trim();

  if (validSrc && !failed) {
    return (
      <img
        src={validSrc}
        alt={`${label} profile picture`}
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className={`${sizeClass} rounded-full object-cover border border-slate-200 bg-slate-100 shrink-0 ${className}`}
      />
    );
  }

  const initials = getUserInitials(name, email);

  return (
    <span
      aria-label={`${label} default avatar`}
      className={`${sizeClass} rounded-full bg-[#1C4178] text-[#FFCA20] border border-[#1C4178]/20 inline-flex items-center justify-center font-black ${textSizeClass} select-none shrink-0 ${className}`}
    >
      {initials || <User className="w-4 h-4" />}
    </span>
  );
}
