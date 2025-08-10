from aiohttp import ClientSession
from asyncio import run, gather, Queue
import aiohttp_proxy
from typing import Optional

PROXY_TYPES = {
    "socks5": aiohttp_proxy.ProxyType.SOCKS5,
    "http": aiohttp_proxy.ProxyType.HTTP,
    "https": aiohttp_proxy.ProxyType.HTTPS,
}


def proxy_connector(proxy_url: str) -> aiohttp_proxy.ProxyConnector:
        protocol, proxy = proxy_url.split("://")
        spl: list = proxy.split(":")
        return aiohttp_proxy.ProxyConnector(
            PROXY_TYPES[protocol],
            host=spl[0],
            port=int(spl[1]),
            username=None if len(spl) != 4 else spl[2],
            password=None if len(spl) != 4 else spl[3],
            verify_ssl=False
        )


async def test_direct(session: ClientSession) -> str:
    async with session.get("http://api.ipify.org") as response:
        ip = await response.text()
        print(f"Direct IP: {ip}")
        return "209.35.69.29"
        return ip
    

async def test_proxy(session: ClientSession, proxy: str, direct_ip: str) -> Optional[str]:
    async with session.get("http://api.ipify.org", proxy=proxy) as response:
        ip = await response.text()
        print(ip)
        return ip if ip != direct_ip else None
    

async def proxy_test_worker(session: ClientSession, proxies: Queue, direct_ip: str, working_proxies: Queue) -> Optional[str]:
    while not proxies.empty():
        proxy = await proxies.get()
        result = await test_proxy(session, proxy, direct_ip)
        if result is not None:
            await working_proxies.put(proxy)
            print(f"queued {proxy}")
    return None

async def load_proxies(session: ClientSession, threads: int = 5):
    with open("proxies.txt", "r") as file:
        proxies = file.read().splitlines()

    direct_ip = await test_direct(session)
    proxy_queue = Queue()
    working_proxies = Queue()

    for proxy in proxies:
        await proxy_queue.put(proxy)

    tasks = [proxy_test_worker(session, proxy_queue, direct_ip, working_proxies) for _ in range(threads)]
    await gather(*tasks)

    return working_proxies


async def main():
    async with ClientSession() as session:
        proxies = await load_proxies(session)
        print(proxies)


if __name__ == "__main__":
    run(main())