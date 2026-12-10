import os
import pytest
import httpx

# Importing backend.main must not load the developer's daily account/data
# configuration before individual fixtures can select their isolated stores.
os.environ['PYTHON_DOTENV_DISABLED'] = '1'


@pytest.fixture(autouse=True)
def no_real_external_http(monkeypatch):
    """Tests must use MockTransport for vendors, never the developer's .env key."""
    sync_send=httpx.HTTPTransport.handle_request
    async_send=httpx.AsyncHTTPTransport.handle_async_request
    def sync(transport,request):
        if request.url.host not in ('127.0.0.1','localhost','testserver'):
            raise AssertionError('测试禁止访问真实外部接口，请使用模拟回复')
        return sync_send(transport,request)
    async def asynchronous(transport,request):
        if request.url.host not in ('127.0.0.1','localhost','testserver'):
            raise AssertionError('测试禁止访问真实外部接口，请使用模拟回复')
        return await async_send(transport,request)
    monkeypatch.setattr(httpx.HTTPTransport,'handle_request',sync)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',asynchronous)

@pytest.fixture(autouse=True)
def manual_worker(monkeypatch):
    # Queue tests explicitly advance the worker; never spawn a real-data worker.
    monkeypatch.setenv('PLANNER_WORKER','0')
