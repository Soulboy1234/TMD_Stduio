"""One product-provider catalog shared by desktop and data CLI entry points."""

from thermodensity.data.providers.base import Provider
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.providers.kyoto_hapi import KyotoHapiProvider
from thermodensity.data.providers.omni import OmniProvider


def supported_providers() -> tuple[Provider, ...]:
    return (OmniProvider(), GfzProvider(), KyotoHapiProvider(), JB2008DriverProvider())
