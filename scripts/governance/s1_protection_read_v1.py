"""WO-C8P: restricted, GET-only proof client. No merge or write methods, no token fallback."""
import io
import json
import urllib.error
import urllib.parse
import urllib.request

_CLASSIC = "branches/main/protection"
_SUITES = "rulesets/rule-suites"
_ROOT = "https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/"
_MAX_BYTES = 2 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Even a redirect from the fixed API host must not receive the credential.
        return None


def _safe_http_error(code, *, explicit_absence=False):
    # Never retain upstream headers, URL, error text or arbitrary response bytes.
    body = b'{"message":"Branch not protected"}' if explicit_absence else b'{}'
    return urllib.error.HTTPError("", code, "PROTECTION_READ", {}, io.BytesIO(body))


class ProtectionReadClient:
    """The owner-scoped token can reach only two exact Archive endpoints, using GET."""
    __slots__ = ("__token", "__reserve")

    def __init__(self, token, reserve):
        self.__token = token
        self.__reserve = reserve

    def get(self, path, params=None):
        if path == _CLASSIC:
            if params is not None:
                raise ValueError("PROTECTION_READ_QUERY_REFUSED")
        elif path == _SUITES:
            if (not isinstance(params, dict) or set(params) != {"ref", "per_page"}
                    or params["ref"] != "refs/heads/main" or type(params["per_page"]) is not int
                    or params["per_page"] not in (1, 5)):
                raise ValueError("PROTECTION_READ_QUERY_REFUSED")
        else:
            raise ValueError("PROTECTION_READ_PATH_REFUSED")
        if not self.__token:
            # Preserve the blocked classic HTTP_403 behaviour; do not make an ordinary-token call.
            raise _safe_http_error(403)
        self.__reserve()
        url = _ROOT + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, method="GET", headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "s1-protection-read-v1",
            "Authorization": "Bearer " + self.__token,
        })
        try:
            with urllib.request.build_opener(_NoRedirect()).open(req, timeout=30) as resp:
                data = resp.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                raise ValueError("PROTECTION_READ_SIZE_UNVERIFIED")
            return json.loads(data)
        except urllib.error.HTTPError as exc:
            explicit = False
            if path == _CLASSIC and exc.code == 404:
                try:
                    doc = json.loads(exc.read(4097))
                    explicit = isinstance(doc, dict) and doc.get("message") == "Branch not protected"
                except (ValueError, OSError, AttributeError, TypeError):
                    pass
            code = exc.code
            try:
                exc.close()
            except (OSError, AttributeError):
                pass
            raise _safe_http_error(code, explicit_absence=explicit) from None
        except (urllib.error.URLError, OSError, ValueError, UnicodeError):
            raise OSError("PROTECTION_READ_UNVERIFIED") from None
