import json
from http.server import BaseHTTPRequestHandler


class VCSRequestHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path == '/push':
            content_length = int(self.headers['Content-Length'])
            post_data = self.rfile.read(content_length)
            push_data = json.loads(post_data.decode())

            # Process pushed objects
            for obj_hash, obj_content in push_data.get("objects", {}).items():
                obj_path = self.server.vcs.objects_dir / obj_hash
                if not obj_path.exists():
                    with open(obj_path, "w") as f:
                        f.write(obj_content)

            # Update branch reference
            branch = push_data.get("branch")
            commit_hash = push_data.get("commit")
            if branch and commit_hash:
                branch_path = self.server.vcs.refs_dir / branch
                with open(branch_path, "w") as f:
                    f.write(commit_hash)

            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Push successful")
        
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        if self.path == '/fetch':
            # Get all branches and their commits
            branches = {}
            refs_dir = self.server.vcs.refs_dir
            if refs_dir.exists():
                for branch_file in refs_dir.iterdir():
                    if branch_file.is_file():
                        with open(branch_file, "r") as f:
                            branches[branch_file.name] = f.read().strip()
            
            # Get all objects for these branches
            objects = {}
            for commit_hash in branches.values():
                objects.update(self.server.vcs._get_objects_to_send(commit_hash))

            response_data = {
                "branches": branches,
                "objects": objects
            }

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(response_data).encode())

        else:
            self.send_response(404)
            self.end_headers()
