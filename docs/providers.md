# Provider presets

In **SIP accounts > Add**, the *Provider* menu fills the server port, transport and codecs for common systems and shows
tips. It defaults to *Generic SIP*, which changes nothing. Presets are starting points: always check your provider's own
documentation, hostnames and ports change. DialDeck registers over UDP or TCP (no TLS toward the upstream yet).

## Generic SIP
Server, username and password from your provider. Port 5060, UDP, codecs G.711 µ-law and A-law.

## FreePBX / Asterisk (PJSIP extension)
Create a PJSIP extension; username is the extension, password is its secret. The server is the PBX's address. If the PBX
listens on a non-default SIP port, set it under Advanced.

## 3CX
Username is the extension. If 3CX shows a separate Authentication ID, put it in *Auth username* (Advanced). Use your 3CX
FQDN as the server and allow this server's IP if registration is refused.

## FRITZ!Box
Server `fritz.box` (or the FRITZ!Box's LAN IP), port 5060, codecs A-law then µ-law. In the FRITZ!Box create a device under
Telephony > Telephony Devices > Set up new device > Telephone > LAN/WLAN (IP telephone) and use that device's username and
password, not your admin login. DialDeck must be able to reach the FRITZ!Box on the network.

## Grandstream UCM
Username is the extension, password its SIP password. The UCM may restrict registrations by network: allow the DialDeck
server's address.

## Yeastar
Use the extension's registration name as username (and *Auth username* if it differs) plus its registration password.
Check that registrations from this server's IP are allowed.

## voip.ms
Create a sub-account and use its username (like `123456_name`) and password. Pick a POP server near you from voip.ms's
list (for example `toronto1.voip.ms`). µ-law is the usual codec.

## Twilio SIP domain
Registration needs a SIP Domain with a Credential List; use a credential's username and password and the domain
(`yourname.sip.twilio.com`) as the server. Twilio recommends TLS, which DialDeck does not support toward the upstream yet:
make sure your domain still permits UDP/TCP registration and use strong credentials.

## Telnyx
Create a SIP connection with credential authentication and use its username and password. Enter the registration server
shown in Telnyx's connection settings.

## Callcentric
Username is your Callcentric number or extension; the password is the SIP password from your account settings, not the web
login. Use the server name Callcentric lists for your account.

## sipgate (Germany)
Use the SIP ID (like `1234567e0`) and SIP password from the web portal's device credentials, and the registrar name shown
there. A-law is the usual codec in Germany.
