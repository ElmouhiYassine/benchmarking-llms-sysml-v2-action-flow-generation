private import MOSAICO::*;
private import ScalarValues::*;

package ExtraStartWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action recordSession : Step {
            agent = solutionAgent;
        }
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

        first start then recordSession;
        first recordSession then receiveRequest;
        first receiveRequest then validateRequest;

        decide validityDecision;
        first validateRequest then validityDecision;
        first validityDecision;
            if validateRequest.isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        join parallelJoin;
        first processPayment then parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
