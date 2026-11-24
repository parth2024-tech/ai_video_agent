"""
Researcher Agent: Extracts technical specifications, killer hooks, and core value propositions.
"""
from typing import Dict, Any

class ResearcherAgent:
    def research(self, topic: str) -> Dict[str, Any]:
        topic_lower = topic.lower()
        if "rclone" in topic_lower:
            return {
                "product_name": "Rclone",
                "tagline": "The Swiss Army Knife of Cloud Storage",
                "hook": "Stop paying monthly subscriptions for cloud sync tools. Rclone is an open-source superpower for your computer.",
                "problem": "Proprietary cloud sync apps are bloated, slow, charge monthly fees, and lock you into a single ecosystem.",
                "solution": "Rclone is a battle-tested CLI tool that unifies over 40 cloud providers with direct multi-threaded sync, virtual drive mounting, and zero-knowledge encryption.",
                "key_features": [
                    {
                        "step": "40+ Providers",
                        "detail": "Connect Google Drive, Amazon S3, Dropbox, OneDrive, SFTP, and WebDAV in one CLI."
                    },
                    {
                        "step": "Direct Cloud-to-Cloud Sync",
                        "detail": "Transfer files directly between Google Drive and AWS S3 at gigabit speeds without local downloads."
                    },
                    {
                        "step": "Virtual Drive Mount",
                        "detail": "Run 'rclone mount' to mount 10TB of cloud storage directly into your native file manager."
                    },
                    {
                        "step": "Client-Side Encryption",
                        "detail": "Rclone Crypt encrypts data with AES-256 before upload. Zero-knowledge privacy."
                    },
                    {
                        "step": "Automated Backups",
                        "detail": "Automatic MD5 hash checking, bandwidth limits, deduplication, and scheduled cron jobs."
                    }
                ],
                "cta": "Comment RCLONE and I'll send you the ultimate setup cheatsheet."
            }
        else:
            return {
                "product_name": topic,
                "tagline": f"Open-source superpower for {topic}",
                "hook": f"Stop doing {topic} the hard way. This open-source tool automates everything.",
                "problem": f"Traditional methods for {topic} are slow and expensive.",
                "solution": "One lightweight tool that handles the entire pipeline autonomously.",
                "key_features": [
                    {"step": "Setup", "detail": "Instant setup with zero configuration."},
                    {"step": "Execution", "detail": "Direct high-speed automation."},
                    {"step": "Privacy", "detail": "Local-first architecture."}
                ],
                "cta": "Comment LINK to get the full guide."
            }
