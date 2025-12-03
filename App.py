import streamlit as st
from textwrap import dedent
import datetime

st.set_page_config(page_title="rsync Backup Script Generator", layout="wide")

st.title("🛠️ rsync Backup Script Generator (for cPanel)")
st.markdown(
    """
This small Streamlit tool generates a ready-to-paste bash script to upload multiple backups to your cPanel account using rsync, extract them, and optionally import SQL files.
Fill the fields below and click Generate Script. You'll get a script you can copy or download.
"""
)

with st.form("config_form"):
    st.header("Hosting & Authentication")
    cpanel_user = st.text_input("cPanel / SSH username", placeholder="e.g. mycpaneluser")
    server_host = st.text_input("Server hostname or IP", placeholder="e.g. 123.45.67.89 or server.example.com")
    ssh_port = st.text_input("SSH port (optional)", placeholder="22 (default)")
    if ssh_port.strip() == "":
        ssh_port = "22"

    st.header("Backup Folder on Your Mac")
    local_folder = st.text_input("Local folder (absolute or ~ path)", value="~/Desktop/site-backups")

    st.header("Destination root on server")
    dest_root = st.text_input("Destination root on server", value="public_html", help="For main domain use 'public_html'. For subdomains use public_html/subfolder or any folder path relative to your home directory")

    st.header("Map backups to destinations (one per line)")
    st.markdown(
        """
Provide lines in the format: local_name => remote_subfolder  OR  local_name (to sync into dest_root).
Examples:
- site1.zip => site1  (will upload to ~/public_html/site1/ and extract)
- site2.tar.gz => beta (will upload to ~/public_html/beta/ and extract)
- uploads-backup => uploads (if it's a local folder)
- database.sql => db (will upload to dest and mark for SQL import)
If you want everything at the root, just put filenames or '.'
"""
    )
    mapping_text = st.text_area("Mappings", height=180, value="site1.zip => site1\nsite2.tar.gz => site2\ndatabase.sql => site2\nuploads-backup => site2/uploads\n.")

    st.header("Database restore options (optional)")
    st.write("If you have .sql files and want the script to include MySQL import commands, add DB credentials below. These will be included as-is in the script and not encrypted. Consider security.")
    db_needed = st.checkbox("Include DB restore commands for .sql files", value=False)
    db_name = st.text_input("Database name", placeholder="dbname") if db_needed else ""
    db_user = st.text_input("DB user", placeholder="dbuser") if db_needed else ""
    db_pass = st.text_input("DB password", placeholder="dbpass") if db_needed else ""
    db_host = st.text_input("DB host", value="localhost") if db_needed else ""

    st.write("")
    st.write("Advanced: add additional rsync flags (default: -avz)")
    rsync_flags = st.text_input("rsync flags", value="-avz")

    submit = st.form_submit_button("Generate Script")

if submit:
    # Basic validation
    errors = []
    if not cpanel_user.strip():
        errors.append("cPanel username is required.")
    if not server_host.strip():
        errors.append("Server hostname/IP is required.")
    if not local_folder.strip():
        errors.append("Local folder is required.")
    if not dest_root.strip():
        errors.append("Destination root is required.")

    if errors:
        for e in errors:
            st.error(e)
        st.stop()

    # Parse mappings
    mappings = []
    for line in mapping_text.splitlines():
        s = line.strip()
        if not s:
            continue
        if "=>" in s:
            left, right = s.split("=>", 1)
            local = left.strip()
            remote_sub = right.strip().strip("/")
        else:
            local = s
            remote_sub = ""  # root
        mappings.append((local, remote_sub))

    # Build script
    now = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    script_lines = []
    script_lines.append("#!/bin/bash")
    script_lines.append(f"# rsync uploader + extractor generated on {now} (UTC)")
    script_lines.append("set -euo pipefail")
    script_lines.append("")
    # ssh options
    ssh_option = f"-p {ssh_port}" if ssh_port and ssh_port != "22" else ""
    script_lines.append(f'CPANEL_USER="{cpanel_user}"')
    script_lines.append(f'SERVER="{server_host}"')
    script_lines.append(f'SSH_PORT="{ssh_port}"')
    script_lines.append(f'LOCAL_FOLDER="{local_folder}"')
    script_lines.append(f'DEST_ROOT="{dest_root}"')
    script_lines.append(f'RSYNC_FLAGS="{rsync_flags}"')
    script_lines.append("")
    script_lines.append('echo "Starting rsync upload(s)..."')
    script_lines.append("")
    # Create remote directories and rsync per mapping
    for local, remote_sub in mappings:
        # Determine remote path
        if remote_sub:
            remote_path = f'~/"$DEST_ROOT"/{remote_sub}'
        else:
            remote_path = f'~/"$DEST_ROOT"'
        # Local path - if '.' then upload whole folder
        if local == ".":
            local_arg = '${LOCAL_FOLDER}/'
            display_local = local_arg
        else:
            local_arg = f'${{LOCAL_FOLDER}}/{local}'
            display_local = local
        # Add mkdir line
        script_lines.append(f'echo "Preparing remote path: {remote_path}"')
        script_lines.append(f'ssh {ssh_option} ${{CPANEL_USER}}@${{SERVER}} "mkdir -p {remote_path}"')
        # Add rsync line
        script_lines.append(f'echo "rsync -> {display_local}  to  {remote_path}"')
        script_lines.append(f'rsync $RSYNC_FLAGS -e "ssh {ssh_option}" {local_arg} ${{CPANEL_USER}}@${{SERVER}}:{remote_path}/')
        script_lines.append("")
    # After uploads, add server-side extraction commands
    script_lines.append('echo "Connecting to server to extract archives and run optional DB imports..."')
    # Build remote commands block
    remote_cmds = []
    remote_cmds.append('set -euo pipefail')
    remote_cmds.append('cd "$HOME/$DEST_ROOT" || exit 1')
    # For each mapping, add extraction logic
    for local, remote_sub in mappings:
        target_dir = f'$HOME/$DEST_ROOT/{remote_sub}' if remote_sub else '$HOME/$DEST_ROOT'
        fname = local if local != "." else ""
        if fname.endswith(".zip"):
            remote_cmds.append(f'if [ -f "{target_dir}/{fname}" ]; then echo "Unzipping {fname} in {target_dir}"; unzip -o "{target_dir}/{fname}" -d "{target_dir}"; fi')
        elif fname.endswith(".tar.gz") or fname.endswith(".tgz"):
            remote_cmds.append(f'if [ -f "{target_dir}/{fname}" ]; then echo "Extracting {fname} in {target_dir}"; tar -xvzf "{target_dir}/{fname}" -C "{target_dir}"; fi')
        elif fname.endswith(".tar"):
            remote_cmds.append(f'if [ -f "{target_dir}/{fname}" ]; then echo "Extracting {fname} in {target_dir}"; tar -xvf "{target_dir}/{fname}" -C "{target_dir}"; fi')
        elif fname.endswith(".sql"):
            if db_needed:
                remote_cmds.append(f'if [ -f "{target_dir}/{fname}" ]; then echo "Importing SQL {fname} into DB {db_name}"; mysql -u"{db_user}" -p"{db_pass}" -h "{db_host}" "{db_name}" < "{target_dir}/{fname}"; fi')
            else:
                remote_cmds.append(f'echo "SQL file {fname} uploaded at {target_dir} (DB import not enabled)."')
        else:
            if fname and not any(fname.endswith(ext) for ext in [".zip", ".tar.gz", ".tgz", ".tar", ".sql"]):
                remote_cmds.append(f'echo "Uploaded file/folder: {target_dir}/{fname} (no automatic extraction configured for this file type)."')
    # Join remote commands into a heredoc to execute via ssh
    ssh_exec = f'ssh {"-p " + ssh_port if ssh_port and ssh_port != "22" else ""} ${{CPANEL_USER}}@${{SERVER}} << "ENDSSH"'
    script_lines.append(ssh_exec)
    for cmd in remote_cmds:
        script_lines.append(cmd)
    script_lines.append('ENDSSH')
    script_lines.append("")
    script_lines.append('echo "All done. Check your site folders and logs on the server."')
    script_text = "\n".join(script_lines)

    # Show and provide download
    st.subheader("Generated Bash Script (ready to paste or download)")
    st.code(script_text, language="bash")
    st.download_button("Download script (.sh)", script_text, file_name="rsync_cpanel_upload.sh", mime="text/x-sh")
    st.success("Script generated. Save it somewhere safe and `chmod +x` before running (chmod +x rsync_cpanel_upload.sh).")
    st.info("Security note: if you included DB credentials they are stored in the script in plain text. Consider manual DB import or using .my.cnf on server for secure imports.")

    # Also write to a file in the container so the user can retrieve it
    out_path = "/mnt/data/rsync_cpanel_upload.sh"
    with open(out_path, "w") as f:
        f.write(script_text)
    st.write(f"Saved a copy to: `{out_path}`")

# If not submitted, show a short sample
else:
    st.info("Fill the form and click Generate Script to produce a ready-to-paste shell script.")
    st.markdown("Sample mapping format:\nsite1.zip => site1\nsite2.tar.gz => site2\ndatabase.sql => site2\nuploads-backup => site2/uploads\n.\n")

