"""Webhook notification system for pipeline validation failures."""
import logging
import requests
from typing import Optional, Dict, Any
from datetime import datetime, timezone
from .url_validator import validate_url_ssrf

logger = logging.getLogger(__name__)


class Notifier:
    """Sends webhook notifications when validation runs fail.

    Supports HTTP webhooks with optional authentication (Bearer token or Basic auth).
    """

    def __init__(
        self,
        webhook_url: Optional[str] = None,
        webhook_auth: Optional[str] = None,
        auth_type: str = "auto"
    ):
        """Initialize notifier with webhook configuration.

        Args:
            webhook_url: URL to send webhook POST requests to
            webhook_auth: Optional authentication string (Bearer token or Basic auth)
            auth_type: Authentication type - 'auto', 'bearer', 'basic', or 'none' (default: 'auto')

        Raises:
            ValueError: If webhook_url is invalid or resolves to a private IP (SSRF protection)
        """
        # Validate webhook URL for SSRF protection
        if webhook_url:
            valid, error_msg = validate_url_ssrf(webhook_url)
            if not valid:
                raise ValueError(f"Invalid webhook URL: {error_msg}")

        self.webhook_url = webhook_url
        self.webhook_auth = webhook_auth
        self.auth_type = auth_type

    def send_notification(self, run_data: Dict[str, Any], stage_results: list = None) -> bool:
        """Send notification about a failed validation run.

        Args:
            run_data: Validation run data (from Database.get_run())
            stage_results: Optional list of stage results

        Returns:
            True if notification sent successfully, False otherwise
        """
        if not self.webhook_url:
            logger.debug("No webhook URL configured, skipping notification")
            return False

        # Only send notifications for failures, errors, and timeouts
        if run_data.get('status') not in ['failed', 'error', 'timeout']:
            logger.debug(f"Run status is '{run_data.get('status')}', not sending notification")
            return False

        try:
            # Build notification payload
            payload = {
                "event": "validation_failure",
                "run_id": run_data.get('id'),
                "pipeline_name": run_data.get('pipeline_name'),
                "status": run_data.get('status'),
                "start_time": run_data.get('start_time'),
                "end_time": run_data.get('end_time'),
                "total_duration_seconds": run_data.get('total_duration_seconds'),
                "error_message": run_data.get('error_message'),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

            # Add stage results if provided
            if stage_results:
                failed_stages = [
                    {
                        "name": s['stage_name'],
                        "type": s['stage_type'],
                        "status": s['status'],
                        "error_message": s.get('error_message'),
                        "duration_seconds": s.get('duration_seconds'),
                    }
                    for s in stage_results
                    if s['status'] in ['failed', 'error']
                ]
                payload['failed_stages'] = failed_stages
                payload['total_stages'] = len(stage_results)

            # Prepare headers
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "pipeline-validator/1.0",
            }

            # Apply authentication if configured
            if self.webhook_auth:
                # Use explicit auth type if specified, otherwise auto-detect
                if self.auth_type == "bearer":
                    # Explicit bearer token
                    if self.webhook_auth.startswith("Bearer "):
                        headers["Authorization"] = self.webhook_auth
                    else:
                        headers["Authorization"] = f"Bearer {self.webhook_auth}"
                elif self.auth_type == "basic":
                    # Explicit basic auth
                    import base64
                    # If already formatted as "Basic xxx", use as-is
                    if self.webhook_auth.startswith("Basic "):
                        headers["Authorization"] = self.webhook_auth
                    else:
                        # Encode username:password
                        encoded = base64.b64encode(self.webhook_auth.encode()).decode()
                        headers["Authorization"] = f"Basic {encoded}"
                elif self.auth_type == "auto":
                    # Auto-detect auth type based on format (backward compatibility)
                    if self.webhook_auth.startswith("Bearer "):
                        headers["Authorization"] = self.webhook_auth
                    elif ":" in self.webhook_auth:
                        # Assume Basic auth format (will be base64 encoded by requests)
                        import base64
                        encoded = base64.b64encode(self.webhook_auth.encode()).decode()
                        headers["Authorization"] = f"Basic {encoded}"
                    else:
                        # Assume Bearer token without prefix
                        headers["Authorization"] = f"Bearer {self.webhook_auth}"
                # auth_type == "none" means no auth header added

            # Send webhook
            logger.info(f"Sending webhook notification to {self.webhook_url}")
            response = requests.post(
                self.webhook_url,
                json=payload,
                headers=headers,
                timeout=(5, 10),  # 5s connect timeout, 10s read timeout
            )

            if response.status_code in [200, 201, 202, 204]:
                logger.info(f"Webhook notification sent successfully (status={response.status_code})")
                return True
            else:
                logger.warning(
                    f"Webhook notification failed with status {response.status_code}: {response.text}"
                )
                return False

        except requests.RequestException as e:
            logger.error(f"Failed to send webhook notification: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error sending webhook notification: {str(e)}", exc_info=True)
            return False
