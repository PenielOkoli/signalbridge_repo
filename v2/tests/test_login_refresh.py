from test_containment import Browser, IsolatedInstallation, PASSWORD


class LoginRefresh(IsolatedInstallation):
    def test_stale_form_is_replaced_without_authentication(self):
        with self.running() as port:
            self.setup_owner(port)
            client = Browser(port)
            client.request("/login")
            old = client.csrf
            client.cookies.clear()
            status, html, _ = client.request("/login", {"password": PASSWORD})
            self.assertEqual(status, 403)
            self.assertIn("A fresh form is ready", html)
            self.assertNotIn(PASSWORD, html)
            self.assertNotEqual(old, client.csrf)
            self.assertEqual(client.request("/status")[0], 401)
            self.assertEqual(client.request("/login", {"password": PASSWORD})[0], 303)
            self.assertEqual(client.request("/status")[0], 200)

    def test_bad_origin_still_denied(self):
        with self.running() as port:
            self.setup_owner(port)
            client = Browser(port)
            client.request("/login")
            status, html, _ = client.request("/login", {"password": PASSWORD}, origin="https://invalid.example")
            self.assertEqual(status, 403)
            self.assertNotIn('name="csrf"', html)
            self.assertEqual(client.request("/status")[0], 401)
