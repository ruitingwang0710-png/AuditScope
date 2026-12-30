"""
app.py - Start of AuditScope:   streamlit run app.py
=====================================================
The pages are in main.py. This file puts the server's side of the defence
around them (V6.1):
  * headers that tell the browser to load nothing from other places, to send
    nothing there and to show the program in no other site's page (screen.py);
  * a check of the host name in every request. A strange site can let its own
    name lead to this computer (DNS rebinding) and would then count as "the
    same site"; the names allowed are in .streamlit/config.toml.
"""
import streamlit as st
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

import screen

app = st.App("main.py", middleware=[
    Middleware(screen.Shield),
    Middleware(TrustedHostMiddleware,
               allowed_hosts=st.get_option("server.allowedHosts") or ["*"])])

if __name__ == "__main__":
    from streamlit import runtime
    if runtime.exists():                     # a server from before V6.1 takes this file for a page
        st.error("程序已更新：请在终端按 Ctrl+C 停止，再用 streamlit run app.py 重新启动。　"
                 "AuditScope was updated: stop it in the terminal with Ctrl+C and start it again "
                 "with: streamlit run app.py")
    else:
        app.run()                            # python app.py
