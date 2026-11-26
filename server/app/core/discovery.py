import logging
import os
import socket
from typing import Optional

from zeroconf import ServiceInfo, Zeroconf

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class DiscoveryService:
    def __init__(self) -> None:
        self.zeroconf: Optional[Zeroconf] = None
        self.info: Optional[ServiceInfo] = None
        self.settings = get_settings()
        self.port = int(os.environ.get("PORT") or os.environ.get("PIXNEST_PORT") or 8000)

    def start(self) -> None:
        try:
            try:
                self.zeroconf = Zeroconf()
            except Exception as e:
                logger.warning("Could not initialize Zeroconf (mDNS): %s. Discovery will be disabled.", e)
                return

            # Get local IP
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                # doesn't even have to be reachable
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
            except Exception:
                ip = "127.0.0.1"
            finally:
                s.close()

            if ip == "127.0.0.1":
                logger.warning("Could not determine local IP, skipping mDNS registration")
                return

            # Service details
            type_ = "_pixnest._tcp.local."
            # Ensure name is unique-ish and valid
            safe_host_name = "".join(c for c in self.settings.host_name if c.isalnum() or c in "- ")
            name = f"{safe_host_name}._pixnest._tcp.local."

            # Properties
            props = {
                "version": "1.0",
                "id": self.settings.host_identifier,
                "path": self.settings.api_prefix,
            }

            try:
                self.info = ServiceInfo(
                    type_,
                    name,
                    addresses=[socket.inet_aton(ip)],
                    port=self.port,
                    properties=props,
                    server=f"{socket.gethostname()}.local.",
                )
            except Exception as e:
                logger.error("Failed to create ServiceInfo: %s", e)
                return

            logger.info("Registering mDNS service: %s on %s:%s", name, ip, self.port)
            try:
                self.zeroconf.register_service(self.info)
            except Exception as e:
                logger.error("Failed to register mDNS service: %s", e)
                # If registration fails, we might want to close zeroconf to avoid socket leaks
                try:
                    self.zeroconf.close()
                except:
                    pass
                self.zeroconf = None
        except Exception as e:
            logger.error("Failed to start mDNS discovery: %s", e)

    def stop(self) -> None:
        if self.zeroconf and self.info:
            logger.info("Unregistering mDNS service")
            try:
                self.zeroconf.unregister_service(self.info)
                self.zeroconf.close()
            except Exception as e:
                logger.error("Error stopping mDNS discovery: %s", e)
            finally:
                self.zeroconf = None
                self.info = None
