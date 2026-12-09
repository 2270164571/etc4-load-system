"""Serve the local UI with explicit browser revalidation after rebuilds."""
from fastapi.staticfiles import StaticFiles


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Keep ETag/Last-Modified and 304 responses, but revalidate before reuse.
        response.headers['Cache-Control'] = 'no-cache'
        return response
