/**
 * Guard React's DOM deletions against nodes moved by external code.
 *
 * react-dom removes children with `parent.removeChild(child)` during commit.
 * Browser extensions (page translators, grammar checkers, password managers)
 * and some embedded widgets relocate DOM nodes, so the parent React recorded
 * no longer owns the child and the native call throws:
 *
 *   "Failed to execute 'removeChild' on 'Node':
 *    The node to be removed is not a child of this node."
 *
 * The error bubbles to GlobalErrorBoundary and replaces the whole page with
 * an error screen. This is far more likely on long conversations because a
 * single commit reconciles hundreds of message nodes at once.
 *
 * Instead of throwing, remove the node from its real parent. Normal React
 * deletions take the untouched original path.
 */

let installed = false;

export function installDomRemoveGuard(): void {
  if (installed || typeof Node === "undefined") return;
  installed = true;

  const original = Node.prototype.removeChild;
  Node.prototype.removeChild = function <T extends Node>(
    this: Node,
    child: T,
  ): T {
    if (child && child.parentNode !== this) {
      if (child.parentNode) {
        child.parentNode.removeChild(child);
      }
      return child;
    }
    return original.call(this, child) as T;
  };
}
