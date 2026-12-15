#!/usr/bin/env python3
from __future__ import annotations

import os
import shelve
import sys
import time
from typing import Any

import requests

#
# Simple command-line tool that obtains forecast from National Weather Service.
#
# API used: https://www.weather.gov/documentation/services-web-api
#

if sys.platform == 'win32':
    CACHE_DIRECTORY = os.path.join(os.path.expanduser('~'),
                                   'AppData', 'Local', 'Weather')
else:
    CACHE_DIRECTORY = os.path.join(os.path.expanduser('~'),
                                   '.cache', 'weather')

# create CACHE_DIRECTORY if needed

if not os.path.exists(CACHE_DIRECTORY):
    os.makedirs(CACHE_DIRECTORY)

cache = shelve.open(os.path.join(CACHE_DIRECTORY, 'nws_api.cache'))

CACHE_GRID_EXPIRATION     = 24 * 3600  #  1 day
CACHE_ALERT_EXPIRATION    = 5  * 60    #  5 minutes
CACHE_FORECAST_EXPIRATION = 15 * 60    # 15 minutes
CACHE_LOCATION_EXPIRATION = 3600       #  1 hour
TOO_MANY_API_CALLS_DELAY  = 60         #  1 minute

AGENT  = '(weather.py, your_email_here@hotmail.com)'
ACCEPT = 'application/geo+json'

#
# Get our location estimate based on IP address; returns None on error.
#
def getLocation() -> dict[str, Any] | None:
    """Return an IP-based location estimate, or None on error."""
    url = 'http://ip-api.com/json/?fields=1097945'
    result = getUrlWithCache(url, CACHE_LOCATION_EXPIRATION,
                             {'Content-type': 'application/json'})
    if isinstance(result, dict) and result.get('status') == 'success':
        return result
    return None

#
# Get the NWS grid for a particular location; returns None on error.
#
def getGrid(latitude: float, longitude: float) -> dict[str, Any] | None:
    """Return the NWS grid/endpoint metadata for a latitude and longitude."""
    url = f'https://api.weather.gov/points/{latitude},{longitude}'
    result = getUrlWithCache(url, CACHE_GRID_EXPIRATION)
    if isinstance(result, dict):
        return result
    return None

#
# Get a forecast; the urls for forecasts are obtained with getGrid().
#
def getUrlWithCache(
    url: str,
    cache_expiration: int = CACHE_FORECAST_EXPIRATION,
    headers: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    """Fetch a JSON URL with simple on-disk caching and retry on rate limits."""
    if headers is None:
        headers = {'User-Agent': AGENT, 'Accept': ACCEPT}

    tim = time.time()
    if url not in cache or cache[url][0] < tim - cache_expiration:
        delay = TOO_MANY_API_CALLS_DELAY
        while True:
            response = requests.get(url, headers=headers, timeout=10)
            if response.status_code == requests.codes.too_many:
                time.sleep(delay)
                delay *= 2
                tim = time.time()
            else:
                break
        if response.status_code == requests.codes.ok:
            cache[url] = (tim, response.json())
        else:
            print(f"*** Error #{response.status_code} for url '{url}'. ***")
            print(response.text)
            return None

    cached = cache[url][1]
    if isinstance(cached, dict):
        return cached
    return None


#
# Main Program, downloads and prints forecast for our location or a location
# specified with latitude/longitude on command-line.
#
if __name__ == '__main__':
    import argparse

    # Command-line parameter checks.
    def latitude(lat: str) -> float:
        """Parse and validate a latitude argument."""
        try:
            lat_f = float(lat)
            if -90 < lat_f < 90:
                return lat_f
        except Exception:
            pass
        raise argparse.ArgumentTypeError(
            'Latitude must be between -90 and 90 degrees.'
        )

    def longitude(lon: str) -> float:
        """Parse and validate a longitude argument."""
        try:
            lon_f = float(lon)
            if -180.0 <= lon_f < 180:
                return lon_f
        except Exception:
            pass
        raise argparse.ArgumentTypeError(
            'Longitude must be between -180 and 180 degrees.'
        )

    def printTitle(title: str, newLine: bool = True) -> None:
        """Print a title with an underline, optionally followed by a blank line."""
        print(title)
        print('=' * len(title))
        if newLine:
            print()
    #
    # Parse command-line.
    #
    parser = argparse.ArgumentParser()
    parser.add_argument("--latitude", type=latitude,
                        help="Latitude for forecast.")
    parser.add_argument("--longitude", type=longitude,
                        help="Longitude for forecast.")
    parser.add_argument("--hourly", action="store_true",
                        help="Request hourly forecast.")
    args = parser.parse_args()

    #
    # Get forecast location if not given in command-line.
    #
    if args.longitude is None or args.latitude is None:
        location = getLocation() # get location estimate based on IP address
        args.latitude = float(location['lat']) if location else 37.7491191
        args.longitude = float(location['lon']) if location else -119.588735

    #
    # Get NWS grid. It contains urls for alerts and forecasts
    #
    grid = getGrid(args.latitude, args.longitude)

    if not grid:
        # Usually fails due to a location outside the US
        sys.exit(1)

    #
    # Get city and state the forecast is for.
    #
    city = grid['properties']['relativeLocation']['properties']['city']
    state = grid['properties']['relativeLocation']['properties']['state']

    #
    # Get urls for alerts and the forecast and hourly forecast.
    #
    forecastUrl = grid['properties']['forecast']
    hourlyForecastUrl = grid['properties']['forecastHourly']
    zoneId = grid['properties']['forecastZone'].split('/')[-1]
    alertUrl = f"https://api.weather.gov/alerts/active/zone/{zoneId}"

    #
    # First of all, download and report alerts if there are any.
    #
    alerts = getUrlWithCache(alertUrl, CACHE_ALERT_EXPIRATION)
    if alerts is not None:
        for alert in alerts.get('features', []):
            properties = alert['properties']
            printTitle(' '.join(properties['headline'].split()),
                       newLine=False)
            if 'description' in properties and properties['description'] is not None:
                print(properties['description'].strip())
            if 'instruction' in properties and properties['instruction'] is not None:
                print(properties['instruction'].strip())
            print()

    #
    # Download and print forecast.
    #
    if not args.hourly:
        forecast = getUrlWithCache(forecastUrl)
        if forecast is None: sys.exit(1)
        printTitle(f'Forecast for {city}, {state}')
        for dayNight in forecast['properties']['periods']:
            printTitle(dayNight['name'], newLine=False)
            print(dayNight['detailedForecast'])
            print()
    else:
        hourlyForecast = getUrlWithCache(hourlyForecastUrl)
        if hourlyForecast is None: sys.exit(1)
        printTitle(f'Hourly Forecast for {city}, {state}')
        for hour in hourlyForecast['properties']['periods']:
            startTime = hour['startTime']
            day = f'{int(startTime[5:7])}/{int(startTime[8:10])}'
            time_int = int(startTime[11:13])
            time_str = 'midnight' if time_int == 0 else f'{time_int} AM' \
                       if time_int < 12 else 'noon' if time_int == 12  else \
                       f'{time_int-12} PM'
            printTitle(f'{day}, {time_str}', newLine=False)
            print(f"{hour['shortForecast']}, "
                  f"{hour['temperature']}°{hour['temperatureUnit']}, "
                  f"Wind {hour['windSpeed']} {hour['windDirection']}.")
            print()
