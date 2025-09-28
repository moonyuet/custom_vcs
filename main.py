from pathlib import Path
from .control import EnhancedVCS, VCSException


# Simple HTTP server for remote operations (simplified)
class SimpleVCSServer:
    def __init__(self, repo_path, host='localhost', port=8000):
        self.repo_path = Path(repo_path)
        self.host = host
        self.port = port
        self.vcs = EnhancedVCS(repo_path)
    
    def start(self):
        """Start the HTTP server"""
        from .server import VCSRequestHandler
        from http.server import HTTPServer
        server = HTTPServer((self.host, self.port), VCSRequestHandler)
        server.vcs = self.vcs
        print(f"VCS server running on {self.host}:{self.port}")
        server.serve_forever()


# CLI Interface
def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Enhanced Version Control System")
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")
    
    # Init command
    subparsers.add_parser("init", help="Initialize a new repository")
    
    # Status command
    subparsers.add_parser("status", help="Show working directory status")
    
    # Commit command
    commit_parser = subparsers.add_parser("commit", help="Create a new commit")
    commit_parser.add_argument("-m", "--message", required=True, help="Commit message")
    commit_parser.add_argument("--allow-empty", action="store_true", help="Allow empty commit")
    
    # Log command
    log_parser = subparsers.add_parser("log", help="Show commit history")
    log_parser.add_argument("-n", "--number", type=int, default=20, help="Number of commits to show")
    log_parser.add_argument("--oneline", action="store_true", help="Show one line per commit")
    
    # Checkout command
    checkout_parser = subparsers.add_parser("checkout", help="Checkout a commit or branch")
    checkout_parser.add_argument("target", help="Commit hash or branch name")
    
    # Branch command
    branch_parser = subparsers.add_parser("branch", help="Create a new branch")
    branch_parser.add_argument("name", help="Remote name")
    
    # Push command
    push_parser = subparsers.add_parser("push", help="Push to remote repository")
    push_parser.add_argument("remote", help="Remote name")
    push_parser.add_argument("branch", nargs="?", help="Branch to push")
    
    # Fetch command
    fetch_parser = subparsers.add_parser("fetch", help="Fetch from remote repository")
    fetch_parser.add_argument("remote", help="Remote name")
    
    # Serve command
    serve_parser = subparsers.add_parser("serve", help="Start VCS server")
    serve_parser.add_argument("--host", default="localhost", help="Server host")
    serve_parser.add_argument("--port", type=int, default=8000, help="Server port")
    
    args = parser.parse_args()
    
    try:
        vcs = EnhancedVCS()
        
        if args.command == "init":
            # Already handled during initialization
            pass
        
        elif args.command == "status":
            vcs.status()
        
        elif args.command == "commit":
            vcs.commit(args.message, args.allow_empty)
        
        elif args.command == "log":
            vcs.log(args.number, args.oneline)
        
        elif args.command == "checkout":
            vcs.checkout(args.target)
        
        elif args.command == "branch":
            vcs.branch(args.name)
        
        elif args.command == "merge":
            vcs.merge(args.branch)
        
        elif args.command == "remote":
            if args.remote_command == "add":
                vcs.add_remote(args.name, args.url)
            elif args.remote_command == "remove":
                vcs.remove_remote(args.name)
        
        elif args.command == "push":
            vcs.push(args.remote, args.branch)
        
        elif args.command == "fetch":
            vcs.fetch(args.remote)
        
        elif args.command == "serve":
            server = SimpleVCSServer(".", args.host, args.port)
            server.start()
        
        else:
            parser.print_help()
            
    except VCSException as e:
        print(f"Error: {e}")
        exit(1)


if __name__ == "__main__":
    main()
