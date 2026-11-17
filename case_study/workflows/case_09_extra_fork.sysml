private import MOSAICO::*;
private import ScalarValues::*;

package ExtraForkWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action receiveRequest : Step {
            agent = solutionAgent;
        }
        action validateRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action rejectRequest : Step {
            agent = solutionAgent;
        }
        action processPayment : Step {
            agent = solutionAgent;
        }
        action arrangeShipment : Step {
            agent = solutionAgent;
        }
        action notifyCustomer : Step {
            agent = solutionAgent;
        }

        first start then initialFork;

        fork initialFork;
        first initialFork then receiveRequest;
        first initialFork then validateRequest;

        first receiveRequest then join initialJoin;
        first validateRequest then initialJoin;

        first initialJoin then decide validityDecision;
            if validateRequest.isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        first processPayment then join parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
