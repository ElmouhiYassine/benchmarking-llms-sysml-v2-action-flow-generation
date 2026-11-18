private import MOSAICO::*;
private import ScalarValues::*;

package ExtraForkWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action collectRequest : Step {
            agent = solutionAgent;
        }
        action verifyRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action rejectRequest : Step {
            agent = solutionAgent;
        }
        action handlePayment : Step {
            agent = solutionAgent;
        }
        action scheduleShipment : Step {
            agent = solutionAgent;
        }
        action notifyCustomer : Step {
            agent = solutionAgent;
        }

        first start then initialFork;

        fork initialFork;
        first initialFork then collectRequest;
        first initialFork then verifyRequest;

        join initialJoin;
        first collectRequest then initialJoin;
        first verifyRequest then initialJoin;

        decide validityDecision;
        first initialJoin then validityDecision;
        first validityDecision;
            if verifyRequest.isValid then parallelFork;
            else rejectRequest;
        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first handlePayment then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
