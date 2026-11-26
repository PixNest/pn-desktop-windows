from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional

@dataclass
class ClientEntry:
    ip: str
    user_agent: str
    last_path: str
    last_seen: datetime
    first_seen: datetime
    device_name: Optional[str] = None
    user_name: Optional[str] = None

_store: Dict[str, ClientEntry] = {}


def record_client(ip: str, user_agent: str, path: str, device_name: Optional[str] = None, user_name: Optional[str] = None) -> None:
    now = datetime.now(timezone.utc)
    if ip in _store:
        entry = _store[ip]
        entry.user_agent = user_agent
        entry.last_path = path
        entry.last_seen = now
        if device_name:
            entry.device_name = device_name
        if user_name:
            entry.user_name = user_name
    else:
        _store[ip] = ClientEntry(
            ip=ip,
            user_agent=user_agent,
            last_path=path,
            last_seen=now,
            first_seen=now,
            device_name=device_name,
            user_name=user_name,
        )


def list_clients(limit: int = 20) -> List[ClientEntry]:
    return sorted(_store.values(), key=lambda e: e.last_seen, reverse=True)[:limit]


def serialize_client(entry: ClientEntry) -> Dict[str, str]:
    # Prefer explicit device/user names when provided; otherwise try to extract from UA
    device = entry.device_name
    if not device or device == "Unknown Device":
        device = _extract_device_name_from_ua(entry.user_agent)
    if not device:
        device = "Unknown Device"
    
    user = entry.user_name or ""
    
    # Try to extract device type from user agent if device_name is generic
    device_type = "Mobile"
    ua = entry.user_agent.lower()
    if "iphone" in ua or "ipad" in ua:
        device_type = "iOS"
    elif "android" in ua:
        device_type = "Android"
    elif "macintosh" in ua or "mac os" in ua:
        device_type = "macOS"
    elif "windows" in ua:
        device_type = "Windows"

    return {
        "ip": entry.ip,
        "device_name": device,
        "device_type": device_type,
        "user_name": user,
        "last_path": entry.last_path,
        "last_seen": entry.last_seen.isoformat(),
        "first_seen": entry.first_seen.isoformat(),
    }


def _extract_device_name_from_ua(user_agent: str) -> str | None:
    """Extract device name from User-Agent string."""
    if not user_agent:
        return None
    
    ua = user_agent.lower()
    
    # iOS devices
    if "iphone" in ua:
        # Try to extract version
        iphone_match = re.search(r'iphone os (\d+)', ua)
        if iphone_match:
            version = iphone_match.group(1)
            return f"iPhone (iOS {version})"
        return "iPhone"
    elif "ipad" in ua:
        ipad_match = re.search(r'os (\d+)', ua)
        if ipad_match:
            version = ipad_match.group(1)
            return f"iPad (iPadOS {version})"
        return "iPad"
    
    # Android devices - try to extract model
    if "android" in ua:
        # Pattern 1: Look for device model after "Android X.X;" like "Samsung SM-G991B"
        model_match = re.search(r'android\s+[\d.]+;?\s+([^\)]*?)(?:\s+build|\))', ua)
        if model_match:
            model_str = model_match.group(1).strip()
            # Clean up the model string
            if model_str and len(model_str) > 2:
                # Remove excessive manufacturer names and clean up
                parts = model_str.split(';')
                if parts:
                    model = parts[0].strip()
                    # Try to extract common manufacturer patterns
                    if 'sm-' in model.lower():  # Samsung
                        return f"Samsung {model.upper()}"
                    elif 'moto' in model.lower():  # Motorola
                        return f"Motorola {model.title()}"
                    elif 'pixel' in model.lower():  # Google Pixel
                        return f"Pixel {model.title()}"
                    elif 'xiaomi' in model.lower() or 'redmi' in model.lower():
                        return f"{model.title()}"
                    elif 'oppo' in model.lower() or 'vivo' in model.lower() or 'oneplus' in model.lower():
                        return f"{model.title()}"
                    elif len(model) > 3:
                        return f"{model.title()}"
        
        # Pattern 2: Try to find model number patterns like "sm-g991b"
        pattern_match = re.search(r'([a-z]{2}-[a-z]\d{3,4}[a-z]?)', ua)
        if pattern_match:
            model = pattern_match.group(1).upper()
            return f"Samsung {model}"
        
        # Pattern 3: Look for build fingerprint
        build_match = re.search(r'build/([a-z0-9_.]+)', ua)
        if build_match:
            return f"Android Device"
        
        # Fallback: just detect Android version
        android_match = re.search(r'android\s+([\d.]+)', ua)
        if android_match:
            version = android_match.group(1)
            return f"Android {version}"
        
        return "Android Device"
    
    # Desktop browsers
    if "macintosh" in ua or "mac os" in ua:
        return "Mac"
    elif "windows" in ua:
        return "Windows PC"
    elif "linux" in ua:
        return "Linux Device"
    
    return None
