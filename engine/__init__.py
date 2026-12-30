"""
Web Intelligence — engine package.

Modules:
    page          HTML parsing layer (Page, JSON-LD helpers)
    fetch         SSRF-safe fetching + robots.txt policy
    crawler       polite, priority-based page discovery
    extract       deterministic entity extraction (emails, phones, people,
                  partners, clients, services, socials, tech)
    intelligence  industry classification, C+R+I+D lead scoring, reports
    demo          bundled demo website (Nexora Technologies)
    store         SQLite persistence
"""

__version__ = "1.0.0"
